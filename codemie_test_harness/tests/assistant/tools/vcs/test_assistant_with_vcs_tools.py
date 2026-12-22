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

from contextlib import contextmanager

import pytest
from hamcrest import assert_that, contains_string, not_

from codemie_sdk.models.assistant import ToolDetails, ToolKitDetails
from codemie_test_harness.tests.enums.tools import (
    Toolkit,
    VcsTool,
)
from codemie_test_harness.tests.test_data.user_mapping_test_data import SlotAssignment
from codemie_test_harness.tests.test_data.vcs_tools_test_data import (
    GITHUB_TOOL_TASK,
    GITLAB_TOOL_TASK,
    RESPONSE_FOR_GITHUB,
    RESPONSE_FOR_GITLAB,
    vcs_tools_test_data,
)
from codemie_test_harness.tests.utils.base_utils import assert_tool_triggered
from codemie_test_harness.tests.utils.constants import vcs_integrations


@pytest.mark.assistant
@pytest.mark.vcs
@pytest.mark.api
@pytest.mark.smokes
@pytest.mark.parametrize(
    "tool_name,prompt,expected_response",
    vcs_tools_test_data,
    ids=[f"{getattr(row, 'values', row)[0]}" for row in vcs_tools_test_data],
)
def test_create_assistant_with_vcs_tool(
    request,
    assistant_utils,
    assistant,
    similarity_check,
    tool_name,
    prompt,
    expected_response,
    seeded,
):
    prompt = seeded(prompt)
    expected_response = seeded(expected_response)

    _integration = request.getfixturevalue(vcs_integrations[tool_name])

    assistant = assistant(Toolkit.VCS, tool_name, settings=_integration)

    response, triggered_tools = assistant_utils.ask_assistant(
        assistant, prompt, minimal_response=False
    )

    assert_tool_triggered(tool_name, triggered_tools)

    similarity_check.check_similarity(response, expected_response)


tool_inclusion_orders = [
    pytest.param((VcsTool.GITHUB, VcsTool.GITLAB), id="github_first"),
    pytest.param((VcsTool.GITLAB, VcsTool.GITHUB), id="gitlab_first"),
]


def _name_the_tool(task: str, tool_name: VcsTool, other_tool_name: VcsTool) -> str:
    """Tell the model which of the two VCS tools serves this request, and to really call it."""
    return (
        f"{task}. This assistant has two tools, '{tool_name.value}' and "
        f"'{other_tool_name.value}'. Call the '{tool_name.value}' tool for this request "
        f"and answer only from its result; do not use the '{other_tool_name.value}' tool "
        "and do not answer without calling a tool."
    )


@contextmanager
def _recorded_chat_responses(assistant_utils):
    """Keep every chat response the assistant client returns, to explain a missing tool call.

    ``ask_assistant`` hands back only the reply text and the triggered tool names, so the
    thoughts (a tool entry with an error is not a triggered tool) would otherwise be lost.
    """
    assistants = assistant_utils.client.assistants
    original_chat = assistants.chat
    responses = []

    def recording_chat(*args, **kwargs):
        response = original_chat(*args, **kwargs)
        responses.append(response)
        return response

    assistants.chat = recording_chat
    try:
        yield responses
    finally:
        assistants.chat = original_chat


def _describe_reply(reply_text, responses, limit: int = 300) -> str:
    thoughts = []
    for response in responses:
        for thought in getattr(response, "thoughts", None) or []:
            author = thought.get("author_name") or "?"
            if author == "Codemie Thoughts":
                continue
            message = str(thought.get("message") or "")[:limit]
            thoughts.append(
                f"{author} (error={bool(thought.get('error', False))}): {message}"
            )
    return (
        f"reply[:{limit}]={str(reply_text)[:limit]!r}; "
        f"tool thoughts={thoughts if thoughts else 'none'}"
    )


def _ask_and_assert_tool_triggered(
    assistant_utils, assistant, task, tool_name: VcsTool, other_tool_name: VcsTool
):
    """Ask for ``task`` through ``tool_name`` and assert that tool was triggered.

    When it was not, the failure carries the reply and the tool thoughts, so the next
    failure shows whether the tool errored or the model never called it.
    """
    with _recorded_chat_responses(assistant_utils) as responses:
        response, triggered_tools = assistant_utils.ask_assistant(
            assistant,
            _name_the_tool(task, tool_name, other_tool_name),
            minimal_response=False,
        )
    try:
        assert_tool_triggered(tool_name, triggered_tools)
    except AssertionError as error:
        raise AssertionError(
            f"{error}\nThe '{tool_name.value}' ask: {_describe_reply(response, responses)}"
        ) from error
    return response


def _ask_github_then_gitlab_tool(
    assistant_utils, assistant, similarity_check, seeded
) -> None:
    """Ask for the seeded GitHub issue, then for the seeded GitLab merge request.

    Each answer must come from its own tool and its own seed, with no authentication failure.
    """
    github_response = _ask_and_assert_tool_triggered(
        assistant_utils,
        assistant,
        seeded(GITHUB_TOOL_TASK),
        VcsTool.GITHUB,
        VcsTool.GITLAB,
    )
    assert_that(
        github_response,
        not_(contains_string("Bad credentials")),
        "The github tool failed to authenticate",
    )
    similarity_check.check_similarity(github_response, seeded(RESPONSE_FOR_GITHUB))

    gitlab_response = _ask_and_assert_tool_triggered(
        assistant_utils,
        assistant,
        seeded(GITLAB_TOOL_TASK),
        VcsTool.GITLAB,
        VcsTool.GITHUB,
    )
    assert_that(
        gitlab_response,
        not_(contains_string("Bad credentials")),
        "The gitlab tool failed to authenticate",
    )
    similarity_check.check_similarity(gitlab_response, seeded(RESPONSE_FOR_GITLAB))


@pytest.mark.assistant
@pytest.mark.vcs
@pytest.mark.github
@pytest.mark.gitlab
@pytest.mark.parametrize("tool_order", tool_inclusion_orders)
@pytest.mark.api
def test_assistant_with_github_and_gitlab_tools_uses_each_tools_pinned_integration(
    assistant_utils,
    assistant_factory,
    default_llm,
    similarity_check,
    seeded,
    github_integration,
    gitlab_integration,
    tool_order,
):
    # @case git-tools-integration-context-leakage_TC_001
    integrations = {
        VcsTool.GITHUB: github_integration,
        VcsTool.GITLAB: gitlab_integration,
    }
    tools = [
        ToolDetails(name=tool_name, settings=integrations[tool_name])
        for tool_name in tool_order
    ]

    vcs_assistant = assistant_factory.create(
        llm_model_type=default_llm.base_name,
        toolkits=[ToolKitDetails(toolkit=Toolkit.VCS, tools=tools)],
    )

    _ask_github_then_gitlab_tool(
        assistant_utils, vcs_assistant, similarity_check, seeded
    )


@pytest.mark.assistant
@pytest.mark.vcs
@pytest.mark.github
@pytest.mark.gitlab
@pytest.mark.parametrize("tool_order", tool_inclusion_orders)
@pytest.mark.api
def test_assistant_with_github_and_gitlab_tools_uses_each_tools_mapped_integration(
    client,
    assistant_utils,
    assistant_factory,
    default_llm,
    similarity_check,
    seeded,
    github_integration,
    gitlab_integration,
    tool_order,
):
    # @case git-tools-integration-context-leakage_TC_001
    # No integration is pinned on the tools: the user's mapping holds one slot per tool,
    # saved under the tool's own name, and the platform picks the slot by that name.
    mapping = {
        VcsTool.GITHUB: github_integration,
        VcsTool.GITLAB: gitlab_integration,
    }
    tools = [ToolDetails(name=tool_name) for tool_name in tool_order]

    vcs_assistant = assistant_factory.create(
        llm_model_type=default_llm.base_name,
        toolkits=[ToolKitDetails(toolkit=Toolkit.VCS, tools=tools)],
    )
    client.assistants.save_user_mapping(
        assistant_id=vcs_assistant.id,
        tools_config=[
            SlotAssignment(
                name=tool_name.value, integration_id=mapping[tool_name].id
            ).to_dict()
            for tool_name in tool_order
        ],
    )

    _ask_github_then_gitlab_tool(
        assistant_utils, vcs_assistant, similarity_check, seeded
    )
