# Copyright 2026 EPAM Systems, Inc. (“EPAM”)
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""API tests for what runs when a cohort leaves out the model an asset is set to.

A chat, a workflow, a generator or a datasource index of a limited member switches to an
allowed model; when the member's cohorts have no model in common the run is refused or fails
with a message that says so. Workflow nodes follow the lists of the workflow's project;
marketplace assets, generators and code indexing follow the cohort.
"""

import pytest
from codemie_sdk.models.datasource import CodeDataSourceType, DataSourceStatus
from codemie_sdk.models.workflow import ExecutionStatus
from hamcrest import (
    assert_that,
    contains_string,
    empty,
    ends_with,
    equal_to,
    greater_than,
    has_entries,
    has_length,
    has_properties,
    not_,
)
from requests import HTTPError

from codemie_test_harness.tests import GITHUB_URL
from codemie_test_harness.tests.test_data.cohort_test_data import (
    ALIGN_COHORTS_ACTION,
    COHORT_DEFAULT_REASON,
    GENERIC_SKILL_ERROR,
    NO_COMMON_MODEL_MESSAGE,
    PUBLIC_REPOSITORY_BRANCH,
    PUBLIC_REPOSITORY_PATH,
    REFUSAL_SOURCE_ONLY,
    REPLACEMENT_ORDER,
    SKILL_REQUEST,
)
from codemie_test_harness.tests.test_data.marketplace_approval_gate_test_data import (
    build_marketplace_submission,
)
from codemie_test_harness.tests.utils.assistant_utils import AssistantUtils
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.cohort_utils import (
    wrong_text_instead_of,
    offered_models,
    refusal_of,
)
from codemie_test_harness.tests.utils.member_assets import (
    REFUSED_RUN_TEST_TIMEOUT,
    REFUSED_RUN_TIMEOUT,
    SHORT_ANSWER_PROMPT,
    MemberWorkflows,
)
from codemie_test_harness.tests.utils.skill_utils import SkillsUtils

# Upper bound for indexing three small files with a summary of each.
INDEXING_TIMEOUT = 240


@pytest.fixture
def cohorts_without_a_common_model(cohort_user, cohort_models, cohort_factory):
    """Factory: puts cohort_user in two cohorts, one allowing A and one allowing B."""

    def _create():
        cohort_factory([cohort_user.email], models=[cohort_models["A"]])
        cohort_factory([cohort_user.email], models=[cohort_models["B"]])

    return _create


# ── Assistant chat ────────────────────────────────────────────────────────────


# @case cohort-management_TC_049
@pytest.mark.assistant
@pytest.mark.llm
@pytest.mark.prod_regression
@pytest.mark.api
def test_assistant_on_a_model_outside_the_cohort_runs_on_an_allowed_one(
    cohort_user, cohort_models, cohort_factory, member_assistants
):
    member = AssistantUtils(cohort_user.client)
    assistant = member_assistants.create(
        cohort_user.client, cohort_models["B"], cohort_user.email
    )
    cohort_factory([cohort_user.email], models=[cohort_models["A"]])

    shown = member.get_assistant_by_id(assistant.id)
    answer = member.ask_assistant(assistant, SHORT_ANSWER_PROMPT)
    answer_after_pick = member.ask_assistant(
        assistant, SHORT_ANSWER_PROMPT, llm_model=cohort_models["B"]
    )

    assert_that(
        shown,
        has_properties(
            llm_model_type=cohort_models["A"],
            effective_llm_model_reason=COHORT_DEFAULT_REASON,
        ),
    )
    assert_that(answer, has_length(greater_than(0)), "the chat must answer")
    assert_that(
        answer_after_pick,
        has_length(greater_than(0)),
        "a chat that picks the model outside the cohort must answer as well",
    )


# @case cohort-management_TC_050
@pytest.mark.xdist_group(name="model_status")
@pytest.mark.assistant
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
@pytest.mark.parametrize(
    "row", REPLACEMENT_ORDER.values(), ids=REPLACEMENT_ORDER.keys()
)
def test_replacement_model_follows_the_stated_order(
    cohort_user,
    cohort_project,
    cohort_models_and_default,
    cohort_factory,
    member_assistants,
    project_utils,
    row,
):
    named = cohort_models_and_default
    assistant = member_assistants.create(
        cohort_user.client, named["C"], cohort_project.name
    )
    project_utils.set_default_model(cohort_project.name, named[row.project_default])
    cohort_factory(
        [cohort_user.email],
        models=[named[model] for model in row.cohort],
        default_model=named[row.cohort_default],
    )

    shown = AssistantUtils(cohort_user.client).get_assistant_by_id(assistant.id)

    assert_that(shown.llm_model_type, equal_to(named[row.expected]))


# @case cohort-management_TC_051
@pytest.mark.assistant
@pytest.mark.llm
@pytest.mark.prod_regression
@pytest.mark.api
def test_chat_is_refused_when_the_cohorts_have_no_model_in_common(
    cohort_user, cohort_models, cohorts_without_a_common_model, member_assistants
):
    assistant = member_assistants.create(
        cohort_user.client, cohort_models["A"], cohort_user.email
    )
    cohorts_without_a_common_model()

    offered = offered_models(cohort_user.client)
    with pytest.raises(HTTPError) as exc_info:
        AssistantUtils(cohort_user.client).ask_assistant(assistant, SHORT_ANSWER_PROMPT)

    assert_that(offered, empty())
    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(refusal.message, equal_to(NO_COMMON_MODEL_MESSAGE))
    assert_that(refusal.details, ends_with(ALIGN_COHORTS_ACTION))


# ── Workflows ─────────────────────────────────────────────────────────────────


# @case cohort-management_TC_054
@pytest.mark.workflow
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
def test_project_of_the_workflow_decides_for_an_assistant_defined_in_it(
    cohort_user,
    cohort_project,
    cohort_models,
    cohorts_without_a_common_model,
    member_workflows,
):
    cohort_project.set_lists(project_list=[cohort_models["A"]])
    workflow = member_workflows.create(
        cohort_user.client, cohort_models["A"], cohort_project.name
    )
    cohorts_without_a_common_model()

    execution = member_workflows.run(cohort_user.client, workflow.id)

    assert_that(
        execution.status,
        equal_to(ExecutionStatus.SUCCEEDED),
        MemberWorkflows.failed_output(cohort_user.client, execution),
    )


# @case cohort-management_TC_054
@pytest.mark.workflow
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
def test_project_of_the_workflow_decides_for_an_assistant_of_another_project(
    cohort_user,
    cohort_project,
    cohort_models,
    cohorts_without_a_common_model,
    member_assistants,
    member_workflows,
):
    cohort_project.set_lists(project_list=[cohort_models["A"]])
    assistant = member_assistants.create(
        cohort_user.client, cohort_models["A"], cohort_user.email
    )
    workflow = member_workflows.create(
        cohort_user.client,
        cohort_models["A"],
        cohort_project.name,
        assistant_id=assistant.id,
    )
    cohorts_without_a_common_model()

    with pytest.raises(HTTPError) as exc_info:
        AssistantUtils(cohort_user.client).ask_assistant(assistant, SHORT_ANSWER_PROMPT)
    execution = member_workflows.run(cohort_user.client, workflow.id)

    assert_that(
        refusal_of(exc_info.value).message,
        equal_to(NO_COMMON_MODEL_MESSAGE),
        "a chat in the assistant's own project, which has no list, must be refused",
    )
    assert_that(
        execution.status,
        equal_to(ExecutionStatus.SUCCEEDED),
        MemberWorkflows.failed_output(cohort_user.client, execution),
    )


# ── Marketplace ───────────────────────────────────────────────────────────────


# @case cohort-management_TC_055
@pytest.mark.marketplace
@pytest.mark.assistant
@pytest.mark.llm
@pytest.mark.api
def test_cohort_decides_for_an_assistant_once_it_is_published(
    client,
    cohort_user,
    cohort_project,
    cohort_models,
    cohort_factory,
    member_assistants,
    marketplace_core_gates,
    publish_assistant_as_global,
):
    cohort_project.set_lists(project_list=[cohort_models["B"]])
    submission = build_marketplace_submission(marketplace_core_gates)
    assistant = member_assistants.create(
        client,
        cohort_models["B"],
        cohort_project.name,
        shared=True,
        assistant_name=submission.name,
        description=submission.description,
        system_prompt=submission.system_prompt,
        categories=submission.categories,
        conversation_starters=submission.conversation_starters,
    )
    cohort_factory([cohort_user.email], models=[cohort_models["A"]])
    member = AssistantUtils(cohort_user.client)
    before = member.get_assistant_by_id(assistant.id)

    publish_assistant_as_global(assistant.id, submission.categories)
    after = member.get_assistant_by_id(assistant.id)

    assert_that(
        before, has_properties(is_global=False, llm_model_type=cohort_models["B"])
    )
    assert_that(
        after, has_properties(is_global=True, llm_model_type=cohort_models["A"])
    )


@pytest.fixture
def shared_workflow_on_b(
    client,
    cohort_project,
    cohort_models,
    cohorts_without_a_common_model,
    member_workflows,
):
    """The admin's workflow on model B, shared in cohort_project, whose list allows B, while
    cohort_user's cohorts have no model in common."""
    cohort_project.set_lists(project_list=[cohort_models["B"]])
    workflow = member_workflows.create(
        client, cohort_models["B"], cohort_project.name, shared=True
    )
    cohorts_without_a_common_model()
    return workflow


# @case cohort-management_TC_055
@pytest.mark.workflow
@pytest.mark.llm
@pytest.mark.api
def test_project_list_decides_for_a_workflow_that_is_not_published(
    cohort_user, shared_workflow_on_b, member_workflows
):
    execution = member_workflows.run(cohort_user.client, shared_workflow_on_b.id)

    assert_that(
        execution.status,
        equal_to(ExecutionStatus.SUCCEEDED),
        "before publishing the project list must decide",
    )


# @case cohort-management_TC_055
@pytest.mark.marketplace
@pytest.mark.workflow
@pytest.mark.llm
@pytest.mark.timeout(REFUSED_RUN_TEST_TIMEOUT)
@pytest.mark.xfail(
    strict=True,
    raises=wrong_text_instead_of(NO_COMMON_MODEL_MESSAGE, REFUSAL_SOURCE_ONLY),
    reason="known bug: a workflow run refused for lack of an allowed model ends with the output 'cohort' instead of the reason",
)
@pytest.mark.api
def test_cohort_decides_for_a_workflow_once_it_is_published(
    cohort_user, shared_workflow_on_b, member_workflows, publish_workflow_as_global
):
    publish_workflow_as_global(shared_workflow_on_b.id)

    execution = member_workflows.run(
        cohort_user.client, shared_workflow_on_b.id, timeout=REFUSED_RUN_TIMEOUT
    )

    assert_that(execution.status, equal_to(ExecutionStatus.FAILED))
    assert_that(
        MemberWorkflows.failed_output(cohort_user.client, execution),
        contains_string(NO_COMMON_MODEL_MESSAGE),
    )


# ── Work that picks its own model ─────────────────────────────────────────────


# @case cohort-management_TC_056
@pytest.mark.skill
@pytest.mark.llm
@pytest.mark.api
def test_skill_generator_runs_on_a_model_of_the_cohort(
    cohort_user, cohort_models, cohort_factory
):
    # A is never the platform default, the model the generator asks for.
    cohort_factory([cohort_user.email], models=[cohort_models["A"]])

    generated = SkillsUtils(cohort_user.client).generate_skill(SKILL_REQUEST)

    assert_that(
        generated,
        has_entries(
            name=not_(empty()), description=not_(empty()), instructions=not_(empty())
        ),
    )


# @case cohort-management_TC_056
@pytest.mark.skill
@pytest.mark.llm
@pytest.mark.xfail(
    strict=True,
    raises=wrong_text_instead_of(NO_COMMON_MODEL_MESSAGE, GENERIC_SKILL_ERROR),
    reason="known bug: the skill generator answers a generic error instead of saying that the cohorts have no model in common",
)
@pytest.mark.api
def test_skill_generator_says_that_the_cohorts_have_no_model_in_common(
    cohort_user, cohorts_without_a_common_model
):
    cohorts_without_a_common_model()

    with pytest.raises(HTTPError) as exc_info:
        SkillsUtils(cohort_user.client).generate_skill(SKILL_REQUEST)

    refusal = refusal_of(exc_info.value)
    assert_that(
        f"{refusal.status} {refusal.message} {refusal.details}",
        contains_string(NO_COMMON_MODEL_MESSAGE),
    )


@pytest.fixture
def index_public_repository(
    cohort_project,
    cohort_models,
    member_datasource_utils,
    member_datasources,
    default_embedding_llm,
):
    """Factory: cohort_user indexes a small public repository with summaries by model A in
    cohort_project, whose list allows A; returns the datasource once indexing stopped."""

    def _index():
        cohort_project.set_lists(project_list=[cohort_models["A"]])
        datasource = member_datasource_utils.create_code_datasource(
            name=get_random_name(),
            project_name=cohort_project.name,
            link=f"{GITHUB_URL}/{PUBLIC_REPOSITORY_PATH}",
            branch=PUBLIC_REPOSITORY_BRANCH,
            index_type=CodeDataSourceType.SUMMARY,
            embeddings_model=default_embedding_llm.base_name,
            summarization_model=cohort_models["A"],
            wait_for_completion=False,
        )
        member_datasources.append(datasource)
        return member_datasource_utils.wait_for_indexing_to_finish(
            datasource.id, timeout=INDEXING_TIMEOUT
        )

    return _index


# @case cohort-management_TC_057
@pytest.mark.datasource
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
def test_code_summaries_run_on_a_model_of_the_cohort(
    cohort_user, cohort_models, cohort_factory, index_public_repository
):
    cohort_factory([cohort_user.email], models=[cohort_models["B"]])

    datasource = index_public_repository()

    assert_that(
        datasource.status,
        equal_to(DataSourceStatus.COMPLETED),
        f"indexing must complete; error: {datasource.error_message}",
    )


# @case cohort-management_TC_057
@pytest.mark.datasource
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.xfail(
    strict=True,
    raises=wrong_text_instead_of(NO_COMMON_MODEL_MESSAGE, REFUSAL_SOURCE_ONLY),
    reason="known bug: indexing refused for lack of an allowed model stores the error text 'cohort' instead of the reason",
)
@pytest.mark.api
def test_code_indexing_fails_without_a_common_model_though_the_project_allows_one(
    cohorts_without_a_common_model, index_public_repository
):
    cohorts_without_a_common_model()

    datasource = index_public_repository()

    assert_that(datasource.status, equal_to(DataSourceStatus.FAILED))
    assert_that(datasource.error_message, contains_string(NO_COMMON_MODEL_MESSAGE))
