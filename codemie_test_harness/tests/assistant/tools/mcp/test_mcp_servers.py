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

import logging
from copy import deepcopy

from codemie_test_harness.tests.conftest import COMMON_ASSISTANT_SYSTEM_PROMPT
from codemie_test_harness.tests.utils.base_utils import assert_tool_triggered
from codemie_test_harness.tests.enums.tools import (
    McpServerTime,
    McpServerFetch,
)

import pytest
from hamcrest import assert_that, contains_string

from codemie_test_harness.tests.test_data.mcp_tool_arguments_test_data import (
    ARGUMENTS_ECHO_MCP_SERVER,
    echo_marker,
    MCP_TOOL_ARGUMENTS_CASES,
    MCP_TOOL_ARGUMENTS_CASE_IDS,
)
from codemie_test_harness.tests.test_data.mcp_server_test_data import (
    time_mcp_server_test_data,
    time_expected_response,
    FETCH_MCP_SERVER,
    fetch_expected_response,
    time_server_prompt,
    fetch_server_prompt,
    mcp_server_assistant_test_data,
)


logger = logging.getLogger(__name__)


@pytest.mark.assistant
@pytest.mark.mcp
@pytest.mark.api
@pytest.mark.parametrize(
    "mcp_server",
    time_mcp_server_test_data,
    ids=[
        f"With config: {data.config is not None}" for data in time_mcp_server_test_data
    ],
)
def test_creation_mcp_server_with_form_configuration(
    assistant_utils, assistant, similarity_check, mcp_server
):
    assistant = assistant(mcp_server=mcp_server)

    response, triggered_tools = assistant_utils.ask_assistant(
        assistant,
        time_server_prompt,
        minimal_response=False,
    )

    assert_tool_triggered(McpServerTime.CONVERT_TIME, triggered_tools)
    similarity_check.check_similarity(response, time_expected_response)


@pytest.mark.assistant
@pytest.mark.mcp
@pytest.mark.api
def test_fetch_mcp_server(assistant_utils, assistant, similarity_check):
    assistant = assistant(mcp_server=FETCH_MCP_SERVER)

    response, triggered_tools = assistant_utils.ask_assistant(
        assistant, fetch_server_prompt, minimal_response=False
    )

    assert_tool_triggered(McpServerFetch.FETCH, triggered_tools)
    similarity_check.check_similarity(response, fetch_expected_response)


@pytest.mark.assistant
@pytest.mark.mcp
@pytest.mark.api
@pytest.mark.parametrize(
    "test_case",
    mcp_server_assistant_test_data,
    ids=[test_case.mcp_server.name for test_case in mcp_server_assistant_test_data],
)
def test_assistant_with_mcp_server(
    assistant_utils, assistant, similarity_check, test_case, request, seeded
):
    """
    Test assistant with various MCP servers.

    Flow:
    - Create an Assistant with specific MCP server (add credentials if required)
    - Send a message to the assistant
    - Verify the response from the assistant
    - Verify appropriate MCP server tool was used (if applicable)
    """
    user_message = seeded(test_case.user_message)
    expected_response = seeded(test_case.expected_response)

    # Get integration fixture if specified
    if test_case.integration_fixture:
        integration = request.getfixturevalue(test_case.integration_fixture)
        mcp_server_with_integration = deepcopy(test_case.mcp_server)
        mcp_server_with_integration.settings = integration
        assistant_obj = assistant(mcp_server=mcp_server_with_integration)
    else:
        assistant_obj = assistant(mcp_server=test_case.mcp_server)

    # Send message to assistant
    response, triggered_tools = assistant_utils.ask_assistant(
        assistant_obj,
        user_message,
        minimal_response=False,
    )

    # Verify expected tools were used
    for expected_tool in test_case.expected_tools:
        assert_tool_triggered(expected_tool, triggered_tools)

    # Verify response matches expected
    similarity_check.check_similarity(response, expected_response)


@pytest.fixture
def conversation(isolated_user):
    """Factory ``(assistant_id) -> conversation id`` of isolated_user; every conversation is
    deleted at teardown."""
    conversation_utils = isolated_user.conversation_utils
    created = []

    def _create(assistant_id: str) -> str:
        conversation_id = conversation_utils.create_conversation(
            initial_assistant_id=assistant_id, folder=""
        ).get("id")
        created.append(conversation_id)
        return conversation_id

    yield _create
    for conversation_id in created:
        try:
            conversation_utils.delete_conversation(conversation_id)
        except Exception as e:
            logger.warning(f"Failed to delete conversation '{conversation_id}': {e}")


def mcp_tool_output(conversation_utils, conversation_id: str, tool) -> str:
    """Every message the given MCP tool left in the saved conversation thoughts, joined.

    The thought author is the tool's display name, matched the way ``assert_tool_triggered``
    matches it (the tool name, or the name with spaces for underscores)."""
    names = (tool.value.lower(), tool.value.replace("_", " ").lower())
    history = conversation_utils.get_conversation_by_id(conversation_id).history
    return "\n".join(
        thought.message or ""
        for item in history
        for thought in item.thoughts or []
        if any(name in (thought.author_name or "").lower() for name in names)
    )


@pytest.mark.assistant
@pytest.mark.mcp
@pytest.mark.api
@pytest.mark.parametrize(
    "build_case",
    MCP_TOOL_ARGUMENTS_CASES,
    ids=MCP_TOOL_ARGUMENTS_CASE_IDS,
)
def test_mcp_tool_arguments_reach_the_server(
    isolated_user, isolated_assistant, conversation, build_case
):
    """
    Arguments the model sends to an MCP tool reach the server, whatever the tool's
    published input schema looks like.

    # @case assistant-strips-mcp-tool-arguments_TC_001

    Flow:
    - Attach a fixture MCP server whose tools publish an empty schema, a property with
      only a description, and a typed declared property; each tool answers with one marker
      derived from the whole arguments object it received (never the values themselves)
    - As a fresh isolated user, ask its assistant, in a saved conversation, to call one
      tool with unique typed arguments
    - Verify the tool was triggered
    - Verify the tool's recorded output contains the marker of the full expected arguments
      object (names, JSON types, nesting). The marker is not in the prompt, and it changes
      if an argument is stripped, renamed, retyped or split, so only arguments that
      travelled through the server unchanged produce it
    """
    arguments_case = build_case()
    assistant = isolated_assistant(
        mcp_servers=[ARGUMENTS_ECHO_MCP_SERVER],
        system_prompt=COMMON_ASSISTANT_SYSTEM_PROMPT,
    )
    conversation_id = conversation(assistant.id)

    _, triggered_tools = isolated_user.assistant_utils.ask_assistant(
        assistant,
        arguments_case.prompt,
        minimal_response=False,
        conversation_id=conversation_id,
    )

    assert_tool_triggered(arguments_case.tool, triggered_tools)
    assert_that(
        mcp_tool_output(
            isolated_user.conversation_utils, conversation_id, arguments_case.tool
        ),
        contains_string(echo_marker(arguments_case.arguments)),
        "The fixture MCP server did not receive the full expected arguments object "
        "(an argument was stripped, renamed, retyped or split before reaching the server)",
    )
