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

"""codemie-opencode areas the ticket calls not verified: resume of an old session, compaction,
tool line counts and the interactive start.

Four independent runs, each in a module-owned CLI home (so its OpenCode database and session
files go away with the home): a session made on the Responses API model and then aged to the
pre-change provider id, a session that compacts, a file-edit session and a TUI session under a
pseudo-terminal. The user's own ``~/.codemie`` and OpenCode data are never touched.
"""

import pytest
from hamcrest import (
    assert_that,
    contains_string,
    equal_to,
    greater_than,
    greater_than_or_equal_to,
    has_item,
    is_,
    is_not,
    matches_regexp,
    not_,
    not_none,
)

from codemie_test_harness.tests.test_data.cli_agent_test_data import (
    BIG_FILE_LINES,
    COMPACTION_PROMPT,
    EDIT_ADDED,
    EDIT_EXPECTED_LINES,
    EDIT_FILE,
    EDIT_REMOVED,
    REMEMBER_PROMPT,
    RESUMED_OLD_MODEL_REFERENCE,
)
from codemie_test_harness.tests.utils.base_utils import poll_until
from codemie_test_harness.tests.utils.cli_agent_session_utils import (
    STACK_TRACE_PATTERN,
    conversation_ids,
    git,
    query_opencode_db,
    tui_diagnostic,
    user_texts,
)
from codemie_test_harness.tests.utils.cli_agent_utils import (
    read_session_record,
    routed_hook_events,
)

CONVERSATION_WAIT_SECONDS = 60


# One xdist group: the CLI specs share the local gateway port, the session CLI home and the
# preview SSO credential. They need a built codemie-code checkout, so a gated default run skips them.
pytestmark = [
    pytest.mark.xdist_group("cli_agents"),
    pytest.mark.requires_setting("CODEMIE_CODE_DIR"),
    pytest.mark.usefixtures("tc8_conversation_cleanup"),
]


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 1
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_resume_of_old_model_session_reports_the_model_unavailable(
    old_session,
):
    """Steps:
    1. `codemie-opencode --resume <old_session> --task ...` on a session stored under
       `openai/gpt-5.1-codex-2025-11-13`: the output reports that model as unavailable and
       there is no stack trace.
    """
    resume = old_session.resume
    assert_that(resume.timed_out, is_(False), resume.describe())
    assert_that(
        resume.output.lower(), contains_string("unavailable"), resume.describe()
    )
    assert_that(
        resume.output, contains_string(RESUMED_OLD_MODEL_REFERENCE), resume.describe()
    )
    assert_that(
        resume.output, not_(matches_regexp(STACK_TRACE_PATTERN)), resume.describe()
    )


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 2
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_resume_of_old_model_session_keeps_the_conversation(
    old_session, tc8_home
):
    """Steps:
    2. The conversation of `old_session` (OpenCode database) still holds the user message
       `remember the word kiwi`.
    """
    assert_that(user_texts(tc8_home, old_session.session_id), has_item(REMEMBER_PROMPT))


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 3
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_long_session_records_a_compaction(compacted, tc8_home):
    """Steps:
    3. A long v2 session (compaction forced by `compaction.reserved` in the project
       `opencode.json`): exit code 0 and the session holds a compaction entry.
    """
    assert_that(compacted.result.returncode, equal_to(0), compacted.result.describe())
    assert_that(
        compacted.opencode_session_id, not_none(), "OpenCode session of the run"
    )
    rows = query_opencode_db(
        tc8_home,
        "SELECT COUNT(*) FROM session_message WHERE session_id = ? AND type = 'compaction'",
        (compacted.opencode_session_id,),
    )
    assert_that(
        rows[0][0], greater_than_or_equal_to(1), "compaction entries in the session"
    )


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 4
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_compaction_session_has_an_id_and_a_hook_log(compacted):
    """Steps:
    4. (precondition of the next test) the compaction session has a CodeMie session id and a
       debug log with routed hook events; without them an empty log would look like the known bug.
    """
    assert_that(compacted.session_id, not_none(), "CodeMie session id of the run")
    assert_that(
        routed_hook_events(compacted.log_lines),
        is_not(equal_to([])),
        "routed hook events of the compaction session",
    )


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 4
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.xfail(strict=True, reason="known bug: compaction-hook-event-not-logged")
def test_opencode_compaction_hook_event_is_logged(compacted):
    """Steps:
    4. The hook log of the compaction session records a compaction hook event at least once
       (event name assumed by the case: any routed hook event whose name mentions compaction).
    """
    events = routed_hook_events(compacted.log_lines)
    compaction_events = [e for e in events if "compact" in e.lower()]
    assert_that(
        compaction_events,
        is_not(equal_to([])),
        f"routed hook events: {sorted(set(events))}",
    )


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 5
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_compacted_session_conversation_syncs_with_all_messages(
    compacted, cli_client
):
    """Steps:
    5. Within 60 seconds the conversation of the compacted session is in
       `GET /v1/conversations`, with more than 2 messages including the prompt from before
       and the answer from after the compaction.
    """
    conversation_id = compacted.opencode_session_id
    assert_that(conversation_id, not_none(), "OpenCode session of the run")
    listed = poll_until(
        lambda: conversation_id in conversation_ids(cli_client),
        bool,
        timeout=CONVERSATION_WAIT_SECONDS,
        interval=5,
    )
    synced = (read_session_record(compacted.home, compacted.session_id) or {}).get(
        "sync"
    ) or {}
    assert_that(
        listed,
        is_(True),
        f"conversation {conversation_id} is not in the conversation list; "
        f"CLI sync record: {synced.get('conversations')}; CodeMie session {compacted.session_id}, "
        f"record keys {sorted((read_session_record(compacted.home, compacted.session_id) or {}))}, "
        f"conversation log: {[line[-160:] for line in compacted.log_lines if 'onversation' in line][-6:]}",
    )
    history = cli_client.conversations.get_conversation(conversation_id).history
    messages = [(item.role.lower(), item.message) for item in history]
    assert_that(len(messages), greater_than(2), f"messages: {messages}")
    assert_that(
        [text for role, text in messages if role == "user"],
        has_item(contains_string(COMPACTION_PROMPT)),
    )
    assert_that(
        [text for role, text in messages if role == "assistant"],
        has_item(contains_string(str(BIG_FILE_LINES - 1))),
    )


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 6
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_edit_task_changes_the_file(edited):
    """Steps:
    6. `codemie-opencode --task "<edit prompt>"` in the scratch folder: exit code 0 and
       `edit-me.txt` holds `one` and `two-changed`, not `three`.
    """
    assert_that(edited.result.returncode, equal_to(0), edited.result.describe())
    lines = (edited.workdir / EDIT_FILE).read_text(encoding="utf-8").splitlines()
    assert_that(lines, equal_to(EDIT_EXPECTED_LINES))


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 7
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.xfail(strict=True, reason="known bug: edit-tool-call-has-no-line-counts")
def test_opencode_edit_tool_call_metrics_carry_the_line_counts(edited):
    """Steps:
    7. The local session metrics of the edit session hold, for the edit tool call, added
       lines = 1 and removed lines = 2 (`fileOperations[].linesAdded` / `linesRemoved`, the
       fields the CLI metrics use), equal to the diff of `edit-me.txt`.
    """
    assert_that(edited.session_id, not_none(), "CodeMie session id of the run")
    operations = [
        operation
        for delta in edited.metric_deltas
        for operation in delta.get("fileOperations", [])
        if str(operation.get("path", "")).endswith(EDIT_FILE)
        and operation.get("type") == "edit"
    ]
    assert_that(
        operations,
        is_not(equal_to([])),
        f"edit file operations of the session metrics (tools: "
        f"{[delta.get('tools') for delta in edited.metric_deltas]})",
    )
    assert_that(sum(op.get("linesAdded", 0) for op in operations), equal_to(EDIT_ADDED))
    assert_that(
        sum(op.get("linesRemoved", 0) for op in operations), equal_to(EDIT_REMOVED)
    )


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 8
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_edit_diff_numstat_matches_the_expected_line_counts(edited):
    """Steps:
    8. `git diff --numstat` of the scratch repo (original file committed) shows 1 added and
       2 removed.
    """
    numstat = git(edited.workdir, "diff", "--numstat").split()
    assert_that(numstat[:3], equal_to([str(EDIT_ADDED), str(EDIT_REMOVED), EDIT_FILE]))


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 9
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_tui_stays_up_and_answers_one_prompt(tui):
    """Steps:
    9. Under a pseudo-terminal `codemie-opencode` with no `--task`: still running after 10
       seconds, and within 120 seconds the screen shows `pong`.
    """
    assert_that(tui["aliveAfterStartup"], is_(True), "process alive after startup wait")
    assert_that(
        tui["promptEchoed"],
        is_(True),
        tui_diagnostic(tui, "prompt never reached the input box"),
    )
    assert_that(
        tui["answerSeen"], is_(True), tui_diagnostic(tui, "no pong within 120 s")
    )


# @case cli_agents_TC_008
# cli_agents_TC_008 coverage: 10
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_tui_exits_cleanly_on_the_quit_keys(tui):
    """Steps:
    10. The quit key sequence (ctrl+d) ends the process with exit code 0.
    """
    assert_that(tui["exited"], is_(True), tui["screenEnd"][-800:])
    assert_that(tui["exitCode"], equal_to(0), tui["screenEnd"][-800:])
