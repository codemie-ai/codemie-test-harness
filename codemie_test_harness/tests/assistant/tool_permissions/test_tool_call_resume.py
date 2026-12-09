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

"""
API test suite — Tool-call confirmation (allow / deny resume)

Every test runs once per research tool (Wikipedia, Google Search, Web
Scrapper) via the ``approval_tool`` fixture (regression).

Covers:
  TC_003  Allow action returns NDJSON stream (AC-3)
  TC_004  Deny action returns NDJSON stream (AC-4)
  TC_007  Both allow and deny paths return StreamingResponse (AC-6)
          Manual approval respected when several research tools
                        are configured on one assistant (AC-4)

All tests require:
  - A conversation that has a pending tool-call checkpoint (``pending_tool_call`` fixture)
"""

from __future__ import annotations


import pytest
import requests
from hamcrest import (
    assert_that,
    equal_to,
    contains_string,
    greater_than,
    has_length,
    has_entries,
)
from requests import HTTPError

from codemie_sdk.models.assistant import ToolCallAction, ToolCallResumeRequest
from codemie_test_harness.tests import API_DOMAIN, VERIFY_SSL
from codemie_test_harness.tests.enums.tools import ResearchToolName
from codemie_test_harness.tests.test_data.tool_call_permissions_test_data import (
    DECISION_NOT_PENDING_MESSAGE,
    approval_research_tools,
    feed_decision_actions,
    get_approval_tool_prompt,
)
from codemie_test_harness.tests.utils.base_utils import assert_error_details
from codemie_test_harness.tests.utils.conversation_utils import read_ndjson
from codemie_test_harness.tests.utils.client_factory import get_client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_NDJSON_MEDIA_TYPE = "application/x-ndjson"


def _consume_resume_stream(response) -> list[dict]:
    """Consume a concatenated-NDJSON streaming response and return all parsed chunks."""
    from codemie_test_harness.tests.assistant.tool_permissions.conftest import (
        _iter_stream_chunks,
    )

    return list(_iter_stream_chunks(response))


def _thought(chunk: dict) -> dict:
    """The chunk's thought; the final chunk carries ``"thought": null``."""
    return chunk.get("thought") or {}


def _saved_thoughts(conversation_id: str) -> list[dict]:
    """Every thought saved in the conversation history, children included.

    Read from the raw conversation JSON: the SDK ``Thought`` model has no
    ``aborted`` field.
    """
    response = requests.get(
        f"{API_DOMAIN}/v1/conversations/{conversation_id}",
        headers={"Authorization": f"Bearer {get_client().token}"},
        verify=VERIFY_SSL,
    )
    response.raise_for_status()

    found: list[dict] = []

    def walk(thoughts) -> None:
        for thought in thoughts or []:
            if isinstance(thought, dict):
                found.append(thought)
                walk(thought.get("children"))

    for item in response.json().get("history") or []:
        walk(item.get("thoughts"))
    return found


# ---------------------------------------------------------------------------
# TC_003 — Allow action triggers tool execution and streams LLM continuation
# ---------------------------------------------------------------------------


@pytest.mark.api
@pytest.mark.assistant
def test_resume_allow_returns_ndjson_stream(pending_tool_call):
    """
    POST /resume with action=allow returns HTTP 200 NDJSON stream that
    contains tool execution output followed by the LLM's continued response.

    AC-3: Clicking Allow invokes the tool and the LLM continues streaming.
    """
    client = get_client()
    assistant_id = pending_tool_call["assistant_id"]
    conversation_id = pending_tool_call["conversation_id"]

    request = ToolCallResumeRequest(
        conversation_id=conversation_id,
        action=ToolCallAction.ALLOW,
        stream=True,
    )

    # Step 1: POST /resume — must return HTTP 200 with NDJSON content type
    response = client.assistants.resume_tool_call(assistant_id, request)

    assert_that(
        response.status_code,
        equal_to(200),
        "POST /resume with action=allow must return HTTP 200",
    )
    assert_that(
        response.headers.get("content-type", ""),
        contains_string(_NDJSON_MEDIA_TYPE),
        "POST /resume with action=allow must return application/x-ndjson content-type",
    )

    # Step 2: Consume the stream — must contain at least one chunk, ending with last=True
    chunks = _consume_resume_stream(response)
    assert_that(
        len(chunks),
        greater_than(0),
        "Resume stream must produce at least one NDJSON chunk",
    )

    last_chunk = chunks[-1]
    assert_that(
        last_chunk.get("last"),
        equal_to(True),
        f"Resume stream must close with a chunk where last=True; got last chunk: {last_chunk}",
    )

    # AC-3: tool ran AND LLM continued — both must be present in the stream.
    # Tool execution is represented as a thought with metadata.replay_type="tool"
    # that has finished (in_progress=False). LLM continuation is a thought from
    # "Codemie Thoughts" that is not interrupted.
    non_final = chunks[:-1]
    tool_executed = any(
        (_thought(chunk).get("metadata") or {}).get("replay_type") == "tool"
        and not _thought(chunk).get("in_progress")
        for chunk in non_final
    )
    llm_continued = any(
        _thought(chunk).get("author_name") == "Codemie Thoughts"
        and not _thought(chunk).get("interrupted")
        for chunk in non_final
    )
    assert_that(
        tool_executed,
        equal_to(True),
        f"Resume allow stream must contain a completed tool-execution thought. Got: {non_final[:5]}",
    )
    assert_that(
        llm_continued,
        equal_to(True),
        f"Resume allow stream must contain a non-interrupted LLM thought. Got: {non_final[:5]}",
    )


# ---------------------------------------------------------------------------
# TC_004 — Deny action injects denial ToolMessages without executing the tool
# ---------------------------------------------------------------------------


@pytest.mark.api
@pytest.mark.assistant
def test_resume_deny_returns_ndjson_stream_with_aborted_thought(pending_tool_call):
    """
    POST /resume with action=deny returns HTTP 200 NDJSON stream in which the
    tool is NOT executed. The denied step is saved in the conversation history
    as an aborted thought with message 'Tool call was denied by the user.'; the
    stream itself does not repeat it.

    AC-4: Clicking Deny injects denial ToolMessages for all tool_call_ids without
    executing the tool; the LLM streams a continuation acknowledging the denial.
    """
    _TOOL_CALL_DENIED = "Tool call was denied by the user."

    client = get_client()
    assistant_id = pending_tool_call["assistant_id"]
    conversation_id = pending_tool_call["conversation_id"]

    request = ToolCallResumeRequest(
        conversation_id=conversation_id,
        action=ToolCallAction.DENY,
        stream=True,
    )

    # Step 1: POST /resume with action=deny — must return HTTP 200 NDJSON
    response = client.assistants.resume_tool_call(assistant_id, request)

    assert_that(
        response.status_code,
        equal_to(200),
        "POST /resume with action=deny must return HTTP 200",
    )
    assert_that(
        response.headers.get("content-type", ""),
        contains_string(_NDJSON_MEDIA_TYPE),
        "POST /resume with action=deny must return application/x-ndjson content-type",
    )

    # Step 2: Consume stream — the tool must not run
    chunks = _consume_resume_stream(response)
    assert_that(
        len(chunks),
        greater_than(0),
        "Deny resume stream must produce at least one NDJSON chunk",
    )

    last_chunk = chunks[-1]
    assert_that(
        last_chunk.get("last"),
        equal_to(True),
        f"Deny resume stream must close with a chunk where last=True; got last chunk: {last_chunk}",
    )

    tool_executed = any(
        (_thought(chunk).get("metadata") or {}).get("replay_type") == "tool"
        and not _thought(chunk).get("in_progress")
        and not _thought(chunk).get("aborted")
        for chunk in chunks
    )
    assert_that(
        tool_executed,
        equal_to(False),
        f"Denied tool call must not be executed. Chunks: {chunks[:5]}",
    )

    # Step 3: The saved history holds the denied step. Both the message AND
    # aborted=True are checked: the message alone would also match a
    # non-aborted thought that happens to include the denial text.
    saved = _saved_thoughts(conversation_id)
    denied_step_saved = any(
        thought.get("message") == _TOOL_CALL_DENIED and thought.get("aborted") is True
        for thought in saved
    )
    assert_that(
        denied_step_saved,
        equal_to(True),
        f"Conversation history must hold a thought with message "
        f"'{_TOOL_CALL_DENIED}' AND aborted=True. Saved thoughts: "
        f"{[(t.get('message'), t.get('aborted')) for t in saved]}",
    )


# ---------------------------------------------------------------------------
# TC_007 — Both allow and deny paths return StreamingResponse
# ---------------------------------------------------------------------------


@pytest.mark.api
@pytest.mark.assistant
@pytest.mark.parametrize("action", [ToolCallAction.ALLOW, ToolCallAction.DENY])
def test_resume_returns_streaming_response_for_both_actions(
    action: ToolCallAction,
    conversation_utils,
    ask_for_approval_assistant,
    approval_tool,
):
    """
    handle_tool_call_resume() returns StreamingResponse(media_type=NDJSON) for
    both the allow and deny paths.  Each parametrized invocation creates its
    own pending checkpoint so the sub-cases are fully independent.

    AC-6: The resumed stream is processed identically to a regular chat response
    for both Allow and Deny decisions.
    """
    from codemie_test_harness.tests.assistant.tool_permissions.conftest import (
        _trigger_tool_call_interruption,
    )

    client = get_client()
    assistant = ask_for_approval_assistant

    # Each parametrize run needs a fresh pending checkpoint
    conversation = conversation_utils.create_conversation(
        initial_assistant_id=assistant.id, folder=""
    )
    conversation_id = conversation.get("id")

    try:
        interrupted = _trigger_tool_call_interruption(
            assistant.id, conversation_id, approval_tool
        )
        if not interrupted:
            pytest.fail(f"No interruption triggered for action={action.value}.")

        request = ToolCallResumeRequest(
            conversation_id=conversation_id,
            action=action,
            stream=True,
        )
        response = client.assistants.resume_tool_call(assistant.id, request)

        assert_that(
            response.status_code,
            equal_to(200),
            f"POST /resume action={action.value} must return HTTP 200",
        )
        assert_that(
            response.headers.get("content-type", ""),
            contains_string(_NDJSON_MEDIA_TYPE),
            f"POST /resume action={action.value} must return application/x-ndjson",
        )

        chunks = _consume_resume_stream(response)
        assert_that(
            len(chunks),
            greater_than(0),
            f"Resume stream for action={action.value} must produce at least one chunk",
        )
        assert_that(
            chunks[-1].get("last"),
            equal_to(True),
            f"Resume stream for action={action.value} must close with last=True",
        )
    finally:
        try:
            conversation_utils.delete_conversation(conversation_id)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Manual approval with several research tools configured
# ---------------------------------------------------------------------------


@pytest.mark.api
@pytest.mark.assistant
@pytest.mark.parametrize("tool", approval_research_tools)
def test_multi_tool_assistant_interrupts_for_each_research_tool(
    tool: ResearchToolName,
    conversation_utils,
    multi_tool_approval_assistant,
):
    """
    An ASK_FOR_APPROVAL assistant with Wikipedia, Google Search and Web
    Scrapper configured together must pause for approval whichever tool the
    LLM calls, and Deny must prevent the tool from running.

    AC-1/AC-4: Manual approval is respected for assistants with several
    research tools. AC-3: a denied tool call is not executed.
    """
    from codemie_test_harness.tests.assistant.tool_permissions.conftest import (
        _trigger_tool_call_interruption,
    )

    client = get_client()
    assistant = multi_tool_approval_assistant
    conversation = conversation_utils.create_conversation(
        initial_assistant_id=assistant.id, folder=""
    )
    conversation_id = conversation.get("id")

    try:
        interrupted = _trigger_tool_call_interruption(
            assistant.id, conversation_id, tool
        )
        assert_that(
            interrupted,
            equal_to(True),
            f"{tool.value} call must pause for approval under the Manual policy",
        )

        response = client.assistants.resume_tool_call(
            assistant.id,
            ToolCallResumeRequest(
                conversation_id=conversation_id,
                action=ToolCallAction.DENY,
                stream=True,
            ),
        )
        chunks = _consume_resume_stream(response)
        tool_executed = any(
            (chunk.get("thought") or {}).get("metadata", {}).get("replay_type")
            == "tool"
            and not (chunk.get("thought") or {}).get("in_progress")
            and not (chunk.get("thought") or {}).get("aborted")
            for chunk in chunks
        )
        assert_that(
            tool_executed,
            equal_to(False),
            f"Denied {tool.value} call must not be executed. Chunks: {chunks[:5]}",
        )
    finally:
        try:
            conversation_utils.delete_conversation(conversation_id)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Decision through the conversation feed (POST /v1/conversations/{id}/decisions)
# ---------------------------------------------------------------------------


# @case s1-agent-in-the-chat_TC_001
@pytest.mark.api
@pytest.mark.assistant
@pytest.mark.parametrize(
    "action, opposite_action, decided_state", feed_decision_actions
)
def test_pending_decision_is_answered_through_conversation_feed(
    action: ToolCallAction,
    opposite_action: ToolCallAction,
    decided_state: str,
    approval_tool: ResearchToolName,
    approval_feed_conversation: str,
    conversation_utils,
):
    """
    A tool call paused for approval is decided on the conversation feed routes:
    the send route streams the turn, the events stream opens with the
    conversation state, the state reads ``waiting`` with the call pending, the
    decision answers with its ack and the resumed turn, and a second, opposite
    decision on the same item is refused because it is no longer pending.
    """
    conversation_id = approval_feed_conversation

    # Step 1: POST /messages — 200 NDJSON generation lines, read to the end
    response = conversation_utils.send_message(
        conversation_id, get_approval_tool_prompt(approval_tool)
    )
    assert_that(response.status_code, equal_to(200), "POST /messages must return 200")
    assert_that(
        response.headers.get("content-type", ""),
        contains_string(_NDJSON_MEDIA_TYPE),
        "POST /messages must stream application/x-ndjson",
    )
    sent_lines = read_ndjson(response)
    assert_that(
        sent_lines,
        has_length(greater_than(0)),
        "POST /messages must stream at least one generation line",
    )
    assert_that(
        sent_lines[-1].get("last"),
        equal_to(True),
        f"The send stream must end with last=True; got {sent_lines[-1]}",
    )

    # Step 2: GET /events (no cursor) opens with conversation_state; GET /state is waiting
    page = conversation_utils.read_events_page(conversation_id)
    assert_that(
        page[0].event,
        equal_to("conversation_state"),
        f"An events stream with no cursor must open with conversation_state; got {page}",
    )
    state = conversation_utils.get_state(conversation_id)
    assert_that(
        state.state.reply,
        equal_to("waiting"),
        f"The state must be waiting while the {approval_tool.value} call is pending",
    )
    pending = [
        event.data["item"]
        for event in page
        if event.event == "decision" and event.data["item"]["state"] == "pending"
    ]
    assert_that(
        pending,
        has_length(1),
        f"The events stream must carry the one pending {approval_tool.value} call",
    )
    item_id = pending[0]["item_id"]

    # Step 3: POST /decisions — 200 NDJSON: the ack, then the resumed turn's lines
    response = conversation_utils.decide(conversation_id, item_id, action)
    assert_that(
        response.status_code,
        equal_to(200),
        f"POST /decisions action={action.value} must return 200",
    )
    assert_that(
        response.headers.get("content-type", ""),
        contains_string(_NDJSON_MEDIA_TYPE),
        "POST /decisions must stream application/x-ndjson",
    )
    decision_lines = read_ndjson(response)
    assert_that(
        decision_lines[0].get("context", {}).get("decision", {}),
        has_entries(item_id=item_id, state=decided_state),
        f"The first line must be the ack of the decision; got {decision_lines[0]}",
    )
    assert_that(
        decision_lines,
        has_length(greater_than(1)),
        "The resumed turn's lines must follow the ack",
    )
    assert_that(
        decision_lines[-1].get("last"),
        equal_to(True),
        f"The decision stream must end with last=True; got {decision_lines[-1]}",
    )

    # Step 4: the opposite decision on the same item — 409, no longer pending
    with pytest.raises(HTTPError) as exc_info:
        conversation_utils.decide(conversation_id, item_id, opposite_action)
    assert_error_details(
        exc_info.value.response, 409, DECISION_NOT_PENDING_MESSAGE, field="message"
    )
