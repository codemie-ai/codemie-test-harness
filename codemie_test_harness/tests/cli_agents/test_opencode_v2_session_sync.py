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

"""codemie-opencode on OpenCode v2: session record, hooks, metrics and conversation sync.

One prompting session (a read-file task) is run once per module and read back through the
CLI's own session files and debug log under the test-owned home, and through the backend
(CLI analytics sessions, conversation list). A second prompting session runs on a database
upgraded from OpenCode v1; a third one starts without a prompt, in the interactive TUI under a
pseudo-terminal, and is ended with the quit key.
"""

import pytest
from hamcrest import (
    assert_that,
    contains_string,
    empty,
    equal_to,
    greater_than_or_equal_to,
    has_item,
    has_length,
    less_than,
    is_in,
    is_not,
    none,
    not_none,
)

from codemie_test_harness.tests.test_data.cli_agent_test_data import (
    NOTES_FILE_CONTENT,
    NOTES_PROMPT,
    SESSION_END_METRIC,
)
from codemie_test_harness.tests.utils.cli_agent_session_utils import (
    assert_end_metric_delivered,
    backend_session_listing,
    delivered_in_backend,
    fail_unless_cli_analytics_enabled,
    history_texts,
    listed_in_backend,
    require_new_conversations,
    trace_ids_of,
)
from codemie_test_harness.tests.utils.cli_agent_utils import (
    TOOL_HOOK_EVENTS,
    debug_log_lines_mentioning,
    read_json_lines,
    routed_hook_events,
    sent_metric_names,
    session_files,
    session_folder_listing,
    stamped_hook_events,
)


# One xdist group: the CLI specs share the local gateway port, the session CLI home and the
# preview SSO credential. They need a built codemie-code checkout, so a gated default run skips them.
pytestmark = [
    pytest.mark.xdist_group("cli_agents"),
    pytest.mark.requires_setting("CODEMIE_CODE_DIR"),
]


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 1
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_task_run_replies_with_the_file_content(prompted):
    """Steps:
    1. `codemie-opencode --task "Read the file notes.txt and reply with its content only"`:
       exit code 0, stdout contains `alpha`, and the CodeMie session id is found.
    """
    assert_that(prompted.result.returncode, equal_to(0), prompted.result.describe())
    assert_that(
        prompted.result.stdout.lower(),
        contains_string(NOTES_FILE_CONTENT),
        prompted.result.describe(),
    )
    assert_that(prompted.session_id, is_not(none()), "CodeMie session id of the run")


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 2
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_session_record_is_completed_with_prompt_and_tool_call(prompted):
    """Steps:
    2. The local session record of that id exists and is `completed`; its metrics list at
       least 1 prompt and at least 1 tool call (the file read).
    """
    record = prompted.record
    assert_that(record, is_not(none()), "session record file")
    assert_that(record["status"], equal_to("completed"))
    deltas = read_json_lines(
        session_files(prompted.home, prompted.session_id).get("metrics")
    )
    prompts = [p for delta in deltas for p in delta.get("userPrompts", [])]
    tool_calls = sum(sum(delta.get("tools", {}).values()) for delta in deltas)
    assert_that(sum(p["count"] for p in prompts), greater_than_or_equal_to(1))
    assert_that([p.get("text") for p in prompts], has_item(NOTES_PROMPT))
    assert_that(
        tool_calls, greater_than_or_equal_to(1), "tool calls in the session metrics"
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 3
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_logs_user_prompt_and_stop_hooks(prompted):
    """Steps:
    3. The debug log of the session shows the UserPromptSubmit hook and the Stop hook (the
       installed `codemie` on PATH runs them) each ran at least once.
    """
    events = routed_hook_events(prompted.log_lines)
    assert_that(
        events, has_item("UserPromptSubmit"), f"hook events: {sorted(set(events))}"
    )
    assert_that(events, has_item("Stop"), f"hook events: {sorted(set(events))}")


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 3
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.xfail(strict=True, reason="known bug: tool-use-hook-event-not-logged")
def test_opencode_v2_logs_a_tool_hook(prompted):
    """Steps:
    3. The debug log of the session shows a tool hook (PreToolUse or PostToolUse) ran at
       least once while the file-read tool call executed.
    """
    events = routed_hook_events(prompted.log_lines)
    assert_that(
        events,
        has_item(is_in(TOOL_HOOK_EVENTS)),
        f"hook events: {sorted(set(events))}",
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 4
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_backend_analytics_knows_the_session_id(prompted, analytics_utils):
    """Steps:
    4. Within 60 seconds the backend CLI analytics knows the session id. Blocked when CLI
       analytics is not enabled on the stand.
    """
    fail_unless_cli_analytics_enabled(
        analytics_utils, "the backend knows the session id"
    )
    assert_that(
        delivered_in_backend(analytics_utils, prompted.session_id),
        not_none(),
        "session in backend CLI analytics",
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 4
# note: `codemie analytics sync status` is not the oracle (it reports the daily webhook/git job only)
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_session_record_and_log_show_the_end_metric_delivered(prompted):
    """Steps:
    4. (a) The session record has a numeric `endMetricSentAt` and no `endMetricSkipped`.
       (b) The session debug log holds `[hook:SessionEnd] Session end metrics sent
       successfully` and no `[hook:SessionEnd] Failed to send metrics`, and shows the
       session end metric sent.
    """
    assert_end_metric_delivered(prompted)
    assert_that(sent_metric_names(prompted.log_lines), has_item(SESSION_END_METRIC))


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 4
# note: step 4 (c), kept apart from (a) and (b) so that a stand without CLI analytics reports
# this one test as blocked while (a) and (b) stay checked
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_backend_session_list_contains_the_session(
    prompted, analytics_utils
):
    """Steps:
    4. (c) `GET /v1/analytics/cli-analytics/sessions` lists the session, matched by trace id
       to the CodeMie session id or the OpenCode session id (assumed). Blocked when CLI
       analytics is not enabled on the stand.
    """
    fail_unless_cli_analytics_enabled(analytics_utils, "the session is listed")
    wanted = trace_ids_of(prompted)
    assert_that(wanted, is_not(empty()), "ids the session may be listed under")
    assert_that(
        listed_in_backend(analytics_utils, wanted),
        is_not(empty()),
        f"session listed in backend CLI analytics under one of {wanted}",
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 5
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_session_creates_one_conversation_with_prompt_and_reply(
    prompted, cli_client
):
    """Steps:
    5. Compared with the conversation list recorded before the run, exactly one new
       conversation exists; its messages contain the prompt text and the reply `alpha`.
    """
    new_ids = require_new_conversations(prompted)
    assert_that(new_ids, has_length(1), "new conversations")
    messages = history_texts(cli_client, new_ids[0])
    assert_that(
        [text for role, text in messages if role.lower() == "user"],
        has_item(contains_string(NOTES_PROMPT)),
    )
    assert_that(
        [text.lower() for role, text in messages if role.lower() == "assistant"],
        has_item(contains_string(NOTES_FILE_CONTENT)),
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 6
# note: step 6 "steps 1-5 repeat", the conversation half (step 5); no analytics gate: the
# conversation list does not depend on the CLI analytics feature
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_upgraded_database_session_creates_one_conversation_with_prompt_and_reply(
    prompted_on_v1_database, cli_client
):
    """Steps:
    6. On a database upgraded from OpenCode v1, exactly one new conversation exists after the
       run; its messages contain the prompt text and the reply `alpha`.
    """
    run = prompted_on_v1_database
    new_ids = require_new_conversations(run)
    assert_that(new_ids, has_length(1), "new conversations")
    messages = history_texts(cli_client, new_ids[0])
    assert_that(
        [text for role, text in messages if role.lower() == "user"],
        has_item(contains_string(NOTES_PROMPT)),
    )
    assert_that(
        [text.lower() for role, text in messages if role.lower() == "assistant"],
        has_item(contains_string(NOTES_FILE_CONTENT)),
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 6
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_v1_upgraded_database_delivers_the_v2_session_and_ignores_stale_v1_ones(
    prompted_on_v1_database,
):
    """Steps:
    6. On a database upgraded from v1, steps 1-2 repeat (the task run exits 0, its session
       record is `completed`) and the new v2 session is delivered as in step 4 (a) and (b);
       no stale v1 session id has a new session record or a debug-log line; the v1
       tables `session`, `message`, `part` keep their row counts.
    """
    run = prompted_on_v1_database
    assert_that(run.result.returncode, equal_to(0), run.result.describe())
    assert_that(run.session_id, is_not(none()), "CodeMie session id of the run")
    assert_that(run.record, is_not(none()), "CodeMie session record of the run")
    assert_that(run.record["status"], equal_to("completed"))
    assert_that(run.stale_ids, is_not(empty()), "stale v1 session ids before the run")
    assert_end_metric_delivered(run)
    new_files = sorted(set(session_folder_listing(run.home)) - set(run.sessions_before))
    assert_that(new_files, is_not(empty()), "new files in ~/.codemie/sessions")
    sessions_dir = run.home.codemie_dir / "sessions"
    contents = {
        name: (sessions_dir / name).read_text(encoding="utf-8", errors="replace")
        for name in new_files
    }
    stale_hits = {
        "new session files named after a stale id": [
            (stale_id, name)
            for stale_id in run.stale_ids
            for name in new_files
            if stale_id in name
        ],
        "new session files that mention a stale id": [
            (stale_id, name)
            for stale_id in run.stale_ids
            for name in new_files
            if stale_id in contents[name]
        ],
        "debug log lines that mention a stale id": [
            (stale_id, line)
            for stale_id in run.stale_ids
            for line in debug_log_lines_mentioning(run.home, stale_id)
        ],
    }
    assert_that(
        stale_hits,
        equal_to({description: [] for description in stale_hits}),
        "stale v1 session ids must not reach the new session",
    )
    assert_that(run.v1_counts_after, equal_to(run.v1_counts_before), "v1 row counts")


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 6
# note: the step 6 backend part ("none appears in the list when 4 (c) is not BLOCKED"); the v2
# session of the run must be listed first, so that an absent stale id is not just a list that is
# not rolled up yet
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_backend_session_list_has_no_stale_v1_session(
    prompted_on_v1_database, analytics_utils
):
    """Steps:
    6. On a database upgraded from v1, `GET /v1/analytics/cli-analytics/sessions` lists the
       new v2 session and none of the stale v1 session ids. Blocked when CLI analytics is not
       enabled on the stand.
    """
    run = prompted_on_v1_database
    assert_that(run.stale_ids, is_not(empty()), "stale v1 session ids before the run")
    fail_unless_cli_analytics_enabled(analytics_utils, "the stale ids are absent")
    wanted = trace_ids_of(run)
    assert_that(
        listed_in_backend(analytics_utils, wanted),
        is_not(empty()),
        f"v2 session listed in backend CLI analytics under one of {wanted}",
    )
    assert_that(
        [i for i in backend_session_listing(analytics_utils) if i in run.stale_ids],
        empty(),
        "stale v1 session ids listed in backend CLI analytics",
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 7
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_promptless_tui_session_ends_with_exit_code_0(promptless):
    """Steps:
    7. `codemie-opencode` started without `--task` under a pseudo-terminal and quit without any
       prompt: exit code 0, and a CodeMie session record exists for it.
    """
    assert_that(
        promptless.outcome["aliveAfterStartup"], equal_to(True), "TUI stayed running"
    )
    assert_that(
        promptless.outcome["exited"],
        equal_to(True),
        promptless.outcome["screenEnd"],
    )
    assert_that(
        promptless.outcome["exitCode"],
        equal_to(0),
        promptless.outcome["screenEnd"],
    )
    assert_that(promptless.session_id, is_not(none()), "CodeMie session id of the run")


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 7
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_promptless_tui_session_has_an_id_and_a_debug_log(promptless):
    """Steps:
    7. (precondition of the next test) the promptless session has a CodeMie session id and debug
       log lines; with an empty log the no-metric check below would pass without proving anything.
    """
    assert_that(promptless.session_id, is_not(none()), "CodeMie session id of the run")
    assert_that(
        promptless.log_lines,
        is_not(empty()),
        "debug log lines of the promptless session",
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 7
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.xfail(strict=True, reason="known bug: promptless-session-sends-metric")
def test_opencode_v2_promptless_tui_session_sends_no_metric(promptless):
    """Steps:
    7. No metrics are reported for that session id: no prompt or tool call in its metrics file
       and no metric logged as sent for it.
    """
    deltas = read_json_lines(
        session_files(promptless.home, promptless.session_id).get("metrics")
    )
    prompts = [p for delta in deltas for p in delta.get("userPrompts", [])]
    assert_that(prompts, empty(), "prompts in the session metrics")
    tool_calls = sum(sum(d.get("tools", {}).values()) for d in deltas)
    assert_that(tool_calls, equal_to(0), "tool calls in the session metrics")
    assert_that(
        sent_metric_names(promptless.log_lines),
        empty(),
        "metrics logged as sent for the promptless session",
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 7
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_promptless_tui_session_is_unknown_to_backend_analytics(
    promptless, analytics_utils
):
    """Steps:
    7. No metrics are reported for that session id: the backend CLI analytics does not know it.
    """
    assert_that(promptless.session_id, is_not(none()), "CodeMie session id of the run")
    fail_unless_cli_analytics_enabled(analytics_utils, "unknown to backend analytics")
    assert_that(
        analytics_utils.find_cli_analytics_session(promptless.session_id),
        none(),
        "promptless session in backend CLI analytics",
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 7
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_promptless_tui_session_adds_no_conversation(promptless):
    """Steps:
    7. No new conversation is added to `GET /v1/conversations` by the promptless session.
    """
    assert_that(
        require_new_conversations(promptless),
        empty(),
        "new conversations after the run",
    )


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 3
# catches: the Stop hook fires only in an interactive session if it is not lost when the process exits
# note: extra check (the case reads the hook log of the `--task` run only): the same hook assertions
# are repeated for an interactive TUI session with one typed prompt, a separate start path of the same
# CLI (AC-3 / AC-12 do not name the session type), kept for the cause named above
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_interactive_session_logs_user_prompt_and_stop_hooks(interactive):
    """Steps:
    3. In an interactive session (TUI, one typed prompt) the debug log shows the UserPromptSubmit
       hook and the Stop hook each ran at least once.
    """
    assert_that(interactive.session_id, not_none(), "CodeMie session id")
    events = routed_hook_events(interactive.log_lines)
    assert_that(
        events, has_item("UserPromptSubmit"), f"hook events: {sorted(set(events))}"
    )
    assert_that(events, has_item("Stop"), f"hook events: {sorted(set(events))}")


# @case cli_agents_TC_003
# cli_agents_TC_003 coverage: 3
# catches: the Stop hook is routed only when the session ends instead of at the end of the turn
# note: extra check (the case only asks that the Stop hook ran, step 3): the ordering Stop before
# SessionEnd is stricter than the case's expected result; it is kept for the named cause above
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_v2_interactive_stop_hook_runs_before_the_session_ends(interactive):
    """Steps:
    3. The Stop hook runs at the end of the assistant turn, while the TUI is still running:
       its log line is older than the SessionEnd line written when the TUI quits.
    """
    stamped = stamped_hook_events(interactive.log_lines)
    stops = [stamp for stamp, name in stamped if name == "Stop"]
    ends = [stamp for stamp, name in stamped if name == "SessionEnd"]
    assert_that(stops, is_not(empty()), f"routed events: {stamped}")
    assert_that(ends, is_not(empty()), f"routed events: {stamped}")
    assert_that(min(stops), less_than(min(ends)), f"routed events: {stamped}")
