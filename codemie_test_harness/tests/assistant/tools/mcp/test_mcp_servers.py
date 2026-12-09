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

from copy import deepcopy

from codemie_test_harness.tests.utils.base_utils import assert_tool_triggered
from codemie_test_harness.tests.enums.tools import (
    McpServerTime,
    McpServerFetch,
)

import pytest
from hamcrest import all_of, assert_that, contains_string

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


@pytest.mark.assistant
@pytest.mark.mcp
@pytest.mark.api
@pytest.mark.parametrize(
    "build_case",
    MCP_TOOL_ARGUMENTS_CASES,
    ids=MCP_TOOL_ARGUMENTS_CASE_IDS,
)
def test_mcp_tool_arguments_reach_the_server(assistant_utils, assistant, build_case):
    """
    Arguments the model sends to an MCP tool reach the server, whatever the tool's
    published input schema looks like.

    # @case assistant-strips-mcp-tool-arguments_TC_001

    Flow:
    - Attach a fixture MCP server whose tools publish an empty schema, a property with
      only a description, and a typed declared property; each tool answers with a marker
      derived from every argument value it received (never the value itself)
    - Ask the assistant to call one tool with a unique value (or values) as arguments and
      to report the tool's result verbatim
    - Verify the tool was triggered
    - Verify the reply contains the marker the server derives from each unique value. The
      markers are not in the prompt, so a value stripped before the server leaves its
      marker out of the reply (or yields the server's MISSING answer)
    """
    arguments_case = build_case()
    assistant = assistant(mcp_server=ARGUMENTS_ECHO_MCP_SERVER)

    response, triggered_tools = assistant_utils.ask_assistant(
        assistant,
        arguments_case.prompt,
        minimal_response=False,
    )

    assert_tool_triggered(arguments_case.tool, triggered_tools)
    expected_markers = [echo_marker(value) for value in arguments_case.sent_values]
    assert_that(
        response,
        all_of(*[contains_string(marker) for marker in expected_markers]),
        "The reply lacks a marker the fixture MCP server derives from a value it "
        "received (the argument was stripped before reaching the server)",
    )
