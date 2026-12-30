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

"""API tests for which models a cohort leaves its members, and which list decides.

A member is offered only the models every limited cohort of theirs allows. In a project the
member's override decides, else the project's own list, else the cohort. A model outside the
deciding list is refused when an asset is created or saved on it.

The admin sets the limits; a fresh plain user reads the models and creates the assets. Tests
that change the status of the "(Autotest)" models share ``xdist_group(name="model_status")``.
"""

import pytest
from codemie_sdk.models.cohort import CohortStatus
from codemie_sdk.models.llm import ModelStatus
from hamcrest import (
    all_of,
    assert_that,
    contains_inanyorder,
    contains_string,
    empty,
    ends_with,
    equal_to,
    has_item,
    has_properties,
    none,
    not_,
)
from requests import HTTPError

from codemie_test_harness.tests.test_data.cohort_test_data import (
    ALL_DEPRECATED_MESSAGE,
    COHORT_DEFAULT_REASON,
    COHORT_NOT_FOUND_MESSAGE,
    DECIDING_LISTS,
    NO_USABLE_MODEL_MESSAGE,
    NOT_ALLOWED_TEXT,
    REFUSAL_SOURCE_ONLY,
    REFUSED_CREATIONS,
    REFUSED_ROUTERS,
    UPDATE_COHORT_ACTION,
    disabled_model,
    not_allowed_by_cohort,
    project_allows_no_models,
)
from codemie_test_harness.tests.utils.assistant_utils import AssistantUtils
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.cohort_utils import (
    NOT_REFUSED,
    full_list_of,
    lasting_models,
    offered_models,
    refusal_of,
    wrong_text_instead_of,
)
from codemie_test_harness.tests.utils.member_assets import (
    REFUSED_RUN_TEST_TIMEOUT,
    REFUSED_RUN_TIMEOUT,
    SHORT_ANSWER_PROMPT,
    MemberWorkflows,
    one_assistant_yaml,
)
from codemie_test_harness.tests.utils.workflow_utils import WorkflowUtils


# ── Who is limited ────────────────────────────────────────────────────────────


# @case cohort-management_TC_035
@pytest.mark.llm
@pytest.mark.prod_regression
@pytest.mark.api
def test_limit_follows_a_membership_change_and_the_models_stay(
    cohort_user, second_cohort_user, cohort_models, cohort_utils, cohort_factory
):
    limited = [cohort_models["A"], cohort_models["B"]]
    full_list = full_list_of(cohort_user.client)
    cohort = cohort_factory(
        [cohort_user.email], models=limited, default_model=cohort_models["B"]
    )

    edited = cohort_utils.edit(
        cohort.id, add=[second_cohort_user.email], remove=[cohort_user.email]
    )

    assert_that(edited, has_properties(status=CohortStatus.READY.value, member_count=1))
    assert_that(
        cohort_utils.get(cohort.id),
        has_properties(models=cohort.models, default_model=cohort_models["B"]),
        "editing the members must keep the models and the default",
    )
    assert_that(
        full_list_of(cohort_user.client),
        contains_inanyorder(*full_list),
        "the removed user must have the full list again",
    )
    assert_that(
        offered_models(second_cohort_user.client),
        contains_inanyorder(*limited),
        "the added user must have only the cohort models",
    )


# @case cohort-management_TC_036
@pytest.mark.llm
@pytest.mark.prod_regression
@pytest.mark.api
def test_deleting_a_cohort_lifts_the_limit_at_once(
    cohort_user, cohort_models, cohort_utils, cohort_factory
):
    full_list = full_list_of(cohort_user.client)
    cohort = cohort_factory([cohort_user.email], models=[cohort_models["A"]])
    limited = offered_models(cohort_user.client)

    cohort_utils.delete(cohort.id)

    assert_that(limited, equal_to([cohort_models["A"]]))
    assert_that(full_list_of(cohort_user.client), contains_inanyorder(*full_list))
    with pytest.raises(HTTPError) as exc_info:
        cohort_utils.get(cohort.id)
    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(404))
    assert_that(refusal.message, equal_to(COHORT_NOT_FOUND_MESSAGE))


# @case cohort-management_TC_036
@pytest.mark.llm
@pytest.mark.prod_regression
@pytest.mark.api
def test_clearing_the_models_of_a_cohort_lifts_the_limit_at_once(
    cohort_user, cohort_models, cohort_utils, cohort_factory
):
    full_list = full_list_of(cohort_user.client)
    cohort = cohort_factory([cohort_user.email], models=[cohort_models["A"]])
    limited = offered_models(cohort_user.client)

    cohort_utils.clear_models(cohort.id)

    assert_that(limited, equal_to([cohort_models["A"]]))
    assert_that(full_list_of(cohort_user.client), contains_inanyorder(*full_list))
    assert_that(
        cohort_utils.get(cohort.id),
        has_properties(models=none(), default_model=none(), member_count=1),
        "the cohort must stay without models",
    )


# @case cohort-management_TC_040
@pytest.mark.llm
@pytest.mark.api
def test_users_outside_a_limited_cohort_keep_their_models(
    cohort_user, second_cohort_user, cohort_models, cohort_factory
):
    member_before = full_list_of(cohort_user.client)
    outsider_before = full_list_of(second_cohort_user.client)

    cohort_factory([cohort_user.email], models=[cohort_models["A"]])
    member_after = offered_models(cohort_user.client)
    outsider_after = full_list_of(second_cohort_user.client)
    cohort_factory([second_cohort_user.email])
    in_cohort_without_models = full_list_of(second_cohort_user.client)

    assert_that(member_before, contains_inanyorder(*outsider_before))
    assert_that(member_after, equal_to([cohort_models["A"]]))
    assert_that(outsider_after, equal_to(outsider_before))
    assert_that(
        in_cohort_without_models,
        equal_to(outsider_before),
        "a cohort without models must limit nobody",
    )


# @case cohort-management_TC_041
@pytest.mark.llm
@pytest.mark.prod_regression
@pytest.mark.api
def test_member_of_several_cohorts_may_use_only_the_common_models(
    cohort_user, cohort_models, cohort_factory
):
    cohort_factory([cohort_user.email], models=[cohort_models["A"], cohort_models["B"]])
    cohort_factory([cohort_user.email], models=[cohort_models["C"], cohort_models["B"]])
    cohort_factory([cohort_user.email])

    models = cohort_user.client.llms.list()

    assert_that(
        [(model.base_name, model.default) for model in models],
        equal_to([(cohort_models["B"], True)]),
        "only the common model must be listed, as the default",
    )


# ── Which list decides ────────────────────────────────────────────────────────


# @case cohort-management_TC_042
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
@pytest.mark.parametrize("row", DECIDING_LISTS.values(), ids=DECIDING_LISTS.keys())
def test_one_list_decides_the_models_of_a_project(
    cohort_user, cohort_project, cohort_models, cohort_factory, row
):
    named = {None: None, **{key: [name] for key, name in cohort_models.items()}}
    cohort_project.set_lists(
        project_list=named[row.project_list], override=named[row.override]
    )
    cohort_factory([cohort_user.email], models=named["A"])

    in_project = offered_models(cohort_user.client, cohort_project.name)
    without_project = offered_models(cohort_user.client)

    assert_that(in_project, equal_to(named[row.expected]))
    assert_that(without_project, equal_to(named["A"]), "the cohort decides elsewhere")


# @case cohort-management_TC_043
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
def test_project_list_stops_deciding_for_a_user_who_left_the_project(
    cohort_user,
    cohort_project,
    cohort_models,
    cohort_factory,
    member_assistants,
    user_utils,
):
    cohort_project.set_lists(project_list=[cohort_models["B"]])
    cohort_factory([cohort_user.email], models=[cohort_models["A"]])
    member = AssistantUtils(cohort_user.client)
    assistant = member_assistants.create(
        cohort_user.client, cohort_models["B"], cohort_project.name
    )
    as_member = member.get_assistant_by_id(assistant.id)

    user_utils.remove_user_from_project(cohort_user.user_id, cohort_project.name)
    cohort_user.client.refresh_token()
    after_leaving = member.get_assistant_by_id(assistant.id)

    assert_that(as_member.llm_model_type, equal_to(cohort_models["B"]))
    assert_that(
        after_leaving,
        has_properties(
            llm_model_type=cohort_models["A"],
            effective_llm_model_reason=COHORT_DEFAULT_REASON,
        ),
        "without access to the project the cohort must decide",
    )


# ── Models that cannot be used ────────────────────────────────────────────────


# @case cohort-management_TC_044
@pytest.mark.xdist_group(name="model_status")
@pytest.mark.llm
@pytest.mark.api
def test_disabled_model_is_not_allowed_though_the_cohort_lists_it(
    cohort_user,
    cohort_models,
    status_test_model,
    llm_model_status_utils,
    cohort_factory,
):
    disabled = status_test_model.base_name
    cohort_factory([cohort_user.email], models=[cohort_models["A"], disabled])
    before = offered_models(cohort_user.client)

    llm_model_status_utils.apply_status(
        disabled, ModelStatus.DISABLED, cohort_user.client
    )

    assert_that(before, contains_inanyorder(cohort_models["A"], disabled))
    assert_that(offered_models(cohort_user.client), equal_to([cohort_models["A"]]))
    with pytest.raises(HTTPError) as exc_info:
        AssistantUtils(cohort_user.client).send_create_assistant_request(
            llm_model_type=disabled, project_name=cohort_user.email
        )
    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(refusal.message, equal_to(disabled_model(disabled)))


# @case cohort-management_TC_045
@pytest.mark.xdist_group(name="model_status")
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
def test_override_without_a_usable_model_is_ignored(
    cohort_user,
    cohort_project,
    cohort_models,
    status_test_model,
    llm_model_status_utils,
    cohort_factory,
):
    disabled = status_test_model.base_name
    cohort_project.set_lists(override=[disabled])
    cohort_factory([cohort_user.email], models=[cohort_models["A"]])
    before = offered_models(cohort_user.client, cohort_project.name)

    llm_model_status_utils.apply_status(disabled, ModelStatus.DISABLED)

    assert_that(before, equal_to([disabled]), "the override decides while it can")
    assert_that(
        offered_models(cohort_user.client, cohort_project.name),
        equal_to([cohort_models["A"]]),
        "the cohort must decide once the override has no usable model",
    )


# @case cohort-management_TC_045
@pytest.mark.xdist_group(name="model_status")
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
def test_project_list_without_a_usable_model_blocks_the_chat(
    cohort_user,
    cohort_project,
    cohort_models,
    status_test_model,
    llm_model_status_utils,
    cohort_factory,
    member_assistants,
):
    disabled = status_test_model.base_name
    cohort_project.set_lists(project_list=[disabled])
    cohort_factory([cohort_user.email], models=[cohort_models["A"]])
    assistant = member_assistants.create(
        cohort_user.client, disabled, cohort_project.name
    )
    llm_model_status_utils.apply_status(disabled, ModelStatus.DISABLED)

    with pytest.raises(HTTPError) as exc_info:
        AssistantUtils(cohort_user.client).ask_assistant(assistant, SHORT_ANSWER_PROMPT)

    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(
        refusal.message, equal_to(project_allows_no_models(cohort_project.name))
    )


# @case cohort-management_TC_046
@pytest.mark.xdist_group(name="model_status")
@pytest.mark.llm
@pytest.mark.api
def test_chat_is_refused_when_every_cohort_model_is_disabled(
    cohort_user,
    cohort_models,
    status_test_model,
    llm_model_status_utils,
    cohort_factory,
    member_assistants,
):
    disabled = status_test_model.base_name
    assistant = member_assistants.create(
        cohort_user.client, cohort_models["A"], cohort_user.email
    )
    cohort_factory([cohort_user.email], models=[disabled])
    llm_model_status_utils.apply_status(
        disabled, ModelStatus.DISABLED, cohort_user.client
    )

    with pytest.raises(HTTPError) as exc_info:
        AssistantUtils(cohort_user.client).ask_assistant(assistant, SHORT_ANSWER_PROMPT)

    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(refusal.message, equal_to(NO_USABLE_MODEL_MESSAGE))
    assert_that(refusal.details, ends_with(UPDATE_COHORT_ACTION))


# @case cohort-management_TC_046
@pytest.mark.xdist_group(name="model_status")
@pytest.mark.workflow
@pytest.mark.llm
@pytest.mark.timeout(REFUSED_RUN_TEST_TIMEOUT)
@pytest.mark.xfail(
    strict=True,
    raises=wrong_text_instead_of(ALL_DEPRECATED_MESSAGE, REFUSAL_SOURCE_ONLY),
    reason="known bug: a workflow run refused for lack of an allowed model ends with the output 'cohort' instead of the reason",
)
@pytest.mark.api
def test_workflow_fails_when_every_cohort_model_is_deprecated(
    cohort_user,
    cohort_models,
    status_test_model,
    llm_model_status_utils,
    cohort_factory,
    member_workflows,
):
    deprecated = status_test_model.base_name
    workflow = member_workflows.create(
        cohort_user.client, cohort_models["A"], cohort_user.email
    )
    cohort_factory([cohort_user.email], models=[deprecated])
    llm_model_status_utils.apply_status(
        deprecated, ModelStatus.DEPRECATED, cohort_user.client
    )

    execution = member_workflows.run(
        cohort_user.client, workflow.id, timeout=REFUSED_RUN_TIMEOUT
    )

    assert_that(execution.status.value, equal_to("Failed"))
    output = MemberWorkflows.failed_output(cohort_user.client, execution)
    assert_that(output, contains_string(ALL_DEPRECATED_MESSAGE))
    assert_that(output, contains_string(UPDATE_COHORT_ACTION))


# ── Routers ───────────────────────────────────────────────────────────────────


# @case cohort-management_TC_047
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
@pytest.mark.parametrize("row", REFUSED_ROUTERS.values(), ids=REFUSED_ROUTERS.keys())
def test_router_is_refused_while_the_cohort_lacks_a_model_it_calls(
    cohort_user,
    cohort_project,
    cohort_router,
    model_outside_router,
    cohort_factory,
    row,
):
    cohort_factory(
        [cohort_user.email], models=[model_outside_router, *row.listed(cohort_router)]
    )

    offered = offered_models(cohort_user.client, cohort_project.name)
    with pytest.raises(HTTPError) as exc_info:
        AssistantUtils(cohort_user.client).send_create_assistant_request(
            llm_model_type=cohort_router.name, project_name=cohort_project.name
        )

    assert_that(offered, has_item(model_outside_router))
    assert_that(offered, not_(has_item(cohort_router.name)))
    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(
        refusal.message,
        all_of(
            contains_string(not_allowed_by_cohort(cohort_router.name)),
            *(contains_string(model) for model in row.missing(cohort_router)),
        ),
        "the refusal must name every model the cohort lacks",
    )


# @case cohort-management_TC_047
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
def test_router_is_offered_when_the_cohort_lists_every_model_it_calls(
    cohort_user, cohort_project, cohort_router, model_outside_router, cohort_factory
):
    listed = [model_outside_router, cohort_router.name, *cohort_router.called]
    cohort_factory([cohort_user.email], models=listed)

    offered = offered_models(cohort_user.client, cohort_project.name)

    assert_that(offered, contains_inanyorder(*listed))


# @case cohort-management_TC_047
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
def test_project_list_allows_a_router_by_its_name_alone(
    cohort_user, cohort_project, cohort_router, model_outside_router, cohort_factory
):
    listed = [model_outside_router, cohort_router.name]
    cohort_project.set_lists(project_list=listed)
    cohort_factory([cohort_user.email], models=[model_outside_router])

    offered = offered_models(cohort_user.client, cohort_project.name)

    assert_that(offered, contains_inanyorder(*listed))


# ── Assets on a model that is not allowed ─────────────────────────────────────


# @case cohort-management_TC_048
@pytest.mark.llm
@pytest.mark.api
def test_hidden_models_are_listed_on_request_but_stay_refused(
    cohort_user, cohort_models, cohort_factory
):
    full_list = full_list_of(cohort_user.client)
    cohort_factory([cohort_user.email], models=[cohort_models["A"]])

    limited = offered_models(cohort_user.client)
    unlimited = cohort_user.client.llms.list_without_cohort_limit()
    with pytest.raises(HTTPError) as exc_info:
        AssistantUtils(cohort_user.client).send_create_assistant_request(
            llm_model_type=cohort_models["B"], project_name=cohort_user.email
        )

    assert_that(limited, equal_to([cohort_models["A"]]))
    assert_that(lasting_models(unlimited), contains_inanyorder(*full_list))
    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(refusal.message, equal_to(not_allowed_by_cohort(cohort_models["B"])))


# @case cohort-management_TC_052
@pytest.mark.assistant
@pytest.mark.llm
@pytest.mark.project
@pytest.mark.api
@pytest.mark.parametrize(
    "row", REFUSED_CREATIONS.values(), ids=REFUSED_CREATIONS.keys()
)
def test_assistant_on_a_model_outside_the_deciding_list_is_refused(
    cohort_user,
    cohort_project,
    cohort_models,
    cohort_factory,
    member_assistants,
    row,
):
    named = {None: None, **{key: [name] for key, name in cohort_models.items()}}
    texts = {
        "refused": cohort_models[row.refused],
        "allowed": cohort_models[row.allowed],
        "project": cohort_project.name,
    }
    cohort_project.set_lists(
        project_list=named[row.project_list], override=named[row.override]
    )
    cohort_factory([cohort_user.email], models=named["A"])
    without_project = offered_models(cohort_user.client)

    with pytest.raises(HTTPError) as exc_info:
        AssistantUtils(cohort_user.client).send_create_assistant_request(
            llm_model_type=texts["refused"], project_name=cohort_project.name
        )
    created = member_assistants.create(
        cohort_user.client, texts["allowed"], cohort_project.name
    )

    assert_that(without_project, equal_to(named["A"]), "the cohort decides elsewhere")
    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(refusal.message, equal_to(row.message.format(**texts)))
    assert_that(refusal.details, equal_to(row.details.format(**texts)))
    stored = AssistantUtils(cohort_user.client).get_assistant_by_id(created.id)
    assert_that(stored.llm_model_type, equal_to(texts["allowed"]))


# @case cohort-management_TC_053
@pytest.mark.assistant
@pytest.mark.llm
@pytest.mark.xfail(
    strict=True,
    raises=NOT_REFUSED,
    reason="known bug: an assistant is updated to a model its owner's cohort does not allow",
)
@pytest.mark.api
def test_saving_an_assistant_with_a_model_outside_the_cohort_is_refused(
    cohort_user, cohort_models, cohort_factory, member_assistants, assistant_utils
):
    member = AssistantUtils(cohort_user.client)
    created = member_assistants.create(
        cohort_user.client, cohort_models["A"], cohort_user.email
    )
    cohort_factory([cohort_user.email], models=[cohort_models["A"]])

    with pytest.raises(HTTPError) as exc_info:
        member.resave_assistant(
            member.get_assistant_by_id(created.id), llm_model_type=cohort_models["B"]
        )

    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(
        f"{refusal.message} {refusal.details}", contains_string(NOT_ALLOWED_TEXT)
    )
    # The admin is in no cohort, so the admin's read shows the stored model.
    assert_that(
        assistant_utils.get_assistant_by_id(created.id).llm_model_type,
        equal_to(cohort_models["A"]),
    )


# @case cohort-management_TC_053
@pytest.mark.workflow
@pytest.mark.llm
@pytest.mark.xfail(
    strict=True,
    raises=NOT_REFUSED,
    reason="known bug: a workflow is created with a model its owner's cohort does not allow",
)
@pytest.mark.api
def test_creating_a_workflow_with_a_model_outside_the_cohort_is_refused(
    cohort_user, cohort_models, cohort_factory, member_workflows
):
    name = get_random_name()
    cohort_factory([cohort_user.email], models=[cohort_models["A"]])

    with pytest.raises(HTTPError) as exc_info:
        member_workflows.create(
            cohort_user.client, cohort_models["B"], cohort_user.email, name=name
        )

    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(
        f"{refusal.message} {refusal.details}", contains_string(NOT_ALLOWED_TEXT)
    )
    assert_that(
        WorkflowUtils(cohort_user.client).find_workflows_by_name(name),
        empty(),
        "a refused workflow must not be stored",
    )


# @case cohort-management_TC_053
@pytest.mark.workflow
@pytest.mark.llm
@pytest.mark.xfail(
    strict=True,
    raises=NOT_REFUSED,
    reason="known bug: a workflow is updated to a model its owner's cohort does not allow",
)
@pytest.mark.api
def test_saving_a_workflow_with_a_model_outside_the_cohort_is_refused(
    cohort_user, cohort_models, cohort_factory, member_workflows
):
    member = WorkflowUtils(cohort_user.client)
    created = member_workflows.create(
        cohort_user.client, cohort_models["A"], cohort_user.email
    )
    cohort_factory([cohort_user.email], models=[cohort_models["A"]])

    with pytest.raises(HTTPError) as exc_info:
        member.update_workflow(
            created, yaml_config=one_assistant_yaml(cohort_models["B"]), wait=False
        )

    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(
        f"{refusal.message} {refusal.details}", contains_string(NOT_ALLOWED_TEXT)
    )
    stored = member.get_workflow(created.id).yaml_config
    assert_that(stored, contains_string(cohort_models["A"]))
    assert_that(stored, not_(contains_string(cohort_models["B"])))
