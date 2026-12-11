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

"""Session helpers of the CodeMie CLI agent specs.

Everything the specs share besides the CLI runner of ``cli_agent_utils``: conversation clean-up,
the OpenCode database, one finished ``--task`` run as a value object, the pseudo-terminal (TUI)
launch, and the Pi MCP / reasoning-effort readers. The specs keep only their test bodies and the
constants their assertions read; the fixtures live in ``cli_agents/conftest.py``.
"""

import json
import logging
import re
import sqlite3
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pytest
from hamcrest import (
    matches_regexp,
    all_of,
    any_of,
    assert_that,
    equal_to,
    greater_than_or_equal_to,
    has_key,
    instance_of,
    not_,
    not_none,
)

from codemie_test_harness.tests.test_data.cli_agent_test_data import (
    PI_PROBE_HELPER,
    PROFILE_LOCAL,
    RESPONSES_API_MODEL,
)
from codemie_test_harness.tests.utils.analytics_utils import AnalyticsUtils
from codemie_test_harness.tests.utils.base_utils import poll_until
from codemie_test_harness.tests.utils.cli_agent_utils import (
    REDACTED,
    V1_TABLES,
    CliHome,
    CliResult,
    argument_after,
    end_metric_log_counts,
    codemie_session_ids,
    last_json_line,
    opencode_process_arguments,
    opencode_sessions,
    read_json_lines,
    read_session_record,
    redact,
    resolve_executable,
    run_cli_agent,
    run_pi_probe,
    same_folder,
    session_files,
    session_log_lines,
    start_cli_agent,
    with_debug_logging,
)
from codemie_test_harness.tests.utils.cli_gateway_utils import llm_unreachable_reason
from codemie_test_harness.tests.utils.cli_process_utils import (
    Overlap,
    leftovers,
    observe_overlap,
    os_listing,
)
from codemie_test_harness.tests.utils.cli_preview_utils import (
    BLOCKED_NO_CLIENT,
    is_preview_stand,
    tui_env,
    tui_jwt_args,
)

DELIVERY_WAIT_SECONDS = 60
TUI_HELPER = Path(__file__).resolve().parents[1] / "cli_agents" / "tui_pty_session.mjs"
# The TUI input placeholder: typing before it shows (and a moment after) can be dropped.
TUI_READY_PATTERN = r"Ask anything"
TUI_READY_TIMEOUT_MS = 30_000
STACK_TRACE_PATTERN = re.compile(
    r"Traceback \(most recent call last\)|^\s+at \S+ \(.*:\d+:\d+\)|UnhandledPromiseRejection",
    re.M,
)


# --- conversations ------------------------------------------------------------------------------


def conversation_ids(client) -> set:
    """Ids of the conversations ``GET /v1/conversations`` lists for the client's account."""
    return {conversation.id for conversation in client.conversations.list()}


def read_conversation_ids(client) -> Optional[set]:
    """The conversation list, or None on the preview stand (no harness client can read it).

    The file- and log-based checks of a session do not need the list; the checks that do call
    ``require_new_conversations``, which fails as ``blocked`` when it was not read.
    """
    return None if is_preview_stand() else conversation_ids(client)


def home_session_ids(home: CliHome) -> set:
    """Ids of every session of the home: its OpenCode sessions and its CodeMie session records.

    A conversation of the CLI carries its session id, so these are the only conversations this
    home can have created.
    """
    codemie_ids = set()
    for path in (home.codemie_dir / "sessions").glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue  # a record that is being written right now
        if isinstance(record, dict) and record.get("sessionId"):
            codemie_ids.add(record["sessionId"])
    return {session["id"] for session in opencode_sessions(home)} | codemie_ids


def new_conversations_since(
    client, home: CliHome, before: Optional[set]
) -> Optional[list]:
    """Ids of the home's own sessions listed now that were not in ``before``; None when ``before``
    was not read.

    Limited to the home's sessions: the harness account is shared, and other tests (other xdist
    workers) create conversations on it while a CLI session runs.
    """
    if before is None:
        return None
    return sorted((conversation_ids(client) - before) & home_session_ids(home))


def blocked_unless(condition, reason: str) -> None:
    """Fail the test as ``blocked`` (not as a product failure) when ``condition`` is falsy."""
    if not condition:
        pytest.fail(f"blocked: {reason}", pytrace=False)


def require_new_conversations(session) -> list:
    """The new conversation ids of a session; blocked where the list could not be read."""
    if session.new_conversation_ids is None:
        pytest.fail(BLOCKED_NO_CLIENT, pytrace=False)
    return session.new_conversation_ids


def delete_conversations(client, owned: set, left_behind_message: str) -> None:
    """Delete the ``owned`` conversations that exist and assert none is left."""
    for conversation_id in owned & conversation_ids(client):
        client.conversations.delete(conversation_id)
    assert_that(owned & conversation_ids(client), equal_to(set()), left_behind_message)


def delete_conversations_of(client, home: CliHome) -> None:
    """Delete the conversations of the home's sessions (conversation id = OpenCode session id)."""
    owned = {session["id"] for session in opencode_sessions(home)}
    delete_conversations(client, owned, "conversations left behind")


def sessions_in(home: CliHome, workdir: Path) -> list:
    """The OpenCode sessions of ``home`` that were started in ``workdir``."""
    return [
        session
        for session in opencode_sessions(home)
        if session["directory"] and same_folder(session["directory"], workdir)
    ]


def release_conversations(request, home: CliHome, label: str, folders=None) -> None:
    """Delete the conversations of the home's OpenCode sessions, or report them where they stay.

    ``folders`` limits it to the sessions started in those working folders; without it every
    top-level session of the home counts (conversation id = OpenCode session id). Preview stand:
    no harness client can sign in, so the ids are printed as a ``LEAKED`` line for deletion by
    hand (ids only, never a token). Local stand: they are deleted with the ``cli_client`` fixture.
    """
    try:
        if folders is None:
            sessions = opencode_sessions(home)
        else:
            sessions = [s for folder in folders for s in sessions_in(home, folder)]
    except Exception as error:  # no OpenCode database: nothing was created
        print(f"{label} cleanup: could not list the sessions ({type(error).__name__})")
        return
    owned = {session["id"] for session in sessions}
    if not owned:
        return
    if is_preview_stand():
        message = (
            f"LEAKED on the preview stand ({len(owned)} conversation(s) of {label}, "
            f"delete by hand): {', '.join(sorted(owned))}"
        )
        logging.getLogger(__name__).warning(message)
        print(message)
        return
    delete_conversations(
        request.getfixturevalue("cli_client"),
        owned,
        f"conversations of {label} were not deleted",
    )


def release_acp_conversation(request, session_id) -> None:
    """Delete the conversation of an ACP session (local) or print its id (preview stand).

    The conversation id equals the OpenCode session id. No harness client can sign in to the
    preview stand, so there the id is printed for manual deletion; the OpenCode session itself
    goes away with the test-owned home.
    """
    if not session_id:
        return
    if is_preview_stand():
        message = (
            "LEAKED on the preview stand (1 conversation of the TC-009 ACP session, delete by "
            f"hand): {session_id}"
        )
        logging.getLogger(__name__).warning(message)
        print(message)
        return
    delete_conversations(
        request.getfixturevalue("cli_client"),
        {session_id},
        "conversation of the ACP session was not deleted",
    )


def history_texts(client, conversation_id: str) -> list:
    """``(role, message)`` pairs of a conversation's history."""
    details = client.conversations.get_conversation(conversation_id)
    return [(item.role, item.message) for item in details.history]


def delivered_in_backend(analytics_utils: AnalyticsUtils, session_id: str):
    """The backend CLI-analytics record of the session, polled for up to the delivery window."""
    return poll_until(
        lambda: analytics_utils.find_cli_analytics_session(session_id),
        not_none().matches,
        timeout=DELIVERY_WAIT_SECONDS,
        interval=5,
    )


def backend_session_listing(
    analytics_utils: AnalyticsUtils, per_page: int = 100
) -> list:
    """Trace ids of every session ``GET /v1/analytics/cli-analytics/sessions`` lists (all pages)."""
    trace_ids, page = [], 0
    while True:
        data = analytics_utils.get_cli_analytics_sessions(
            page=page, per_page=per_page
        ).data
        trace_ids.extend(row.trace_id for row in data.sessions)
        page += 1
        if not data.sessions or len(trace_ids) >= data.total:
            return trace_ids


def listed_in_backend(analytics_utils: AnalyticsUtils, wanted_ids: list) -> list:
    """The ``wanted_ids`` the backend session list holds, polled for up to the delivery window.

    Returns as soon as one of them is listed, otherwise after the window with what was last listed.
    """
    return poll_until(
        lambda: [
            i for i in backend_session_listing(analytics_utils) if i in wanted_ids
        ],
        bool,
        timeout=DELIVERY_WAIT_SECONDS,
        interval=5,
    )


def trace_ids_of(session) -> list:
    """The ids a backend list entry may carry for a run: its CodeMie and its OpenCode session ids."""
    opencode_ids = [s["id"] for s in sessions_in(session.home, session.workdir)]
    return [i for i in [session.session_id, *opencode_ids] if i]


def fail_unless_cli_analytics_enabled(
    analytics_utils: AnalyticsUtils, what: str
) -> None:
    """Fail as ``blocked`` when the backend CLI analytics feature is off on this stand."""
    if not analytics_utils.is_cli_analytics_enabled():
        pytest.fail(
            f"blocked: backend CLI analytics is not enabled on this stand; '{what}' "
            "cannot be observed",
            pytrace=False,
        )


def assert_end_metric_delivered(run) -> None:
    """Step 4 (a) and (b): the record carries a numeric ``endMetricSentAt`` and no
    ``endMetricSkipped``; the session debug log holds the SessionEnd "sent successfully" line
    and no "Failed to send metrics" line."""
    record = run.record
    assert_that(record, not_none(), "CodeMie session record of the run")
    assert_that(
        record.get("endMetricSentAt"),
        all_of(any_of(instance_of(int), instance_of(float)), not_(instance_of(bool))),
        "endMetricSentAt of the session record",
    )
    assert_that(
        record, not_(has_key("endMetricSkipped")), "endMetricSkipped on the record"
    )
    sent, failed = end_metric_log_counts(run.log_lines)
    assert_that(
        sent,
        greater_than_or_equal_to(1),
        "'Session end metrics sent successfully' lines of this session",
    )
    assert_that(failed, equal_to(0), "'Failed to send metrics' lines of this session")


def fail_unless_launcher_observed(watch) -> None:
    """Fail as ``blocked`` when no process listing saw the launcher alive (the check on the
    processes it started would observe nothing)."""
    if watch.alive_samples < 1:
        pytest.fail(
            "blocked: could not observe the launcher alive (no OS listing was taken while "
            "it ran), so the no-OpenCode-process check observed nothing",
            pytrace=False,
        )


def fail_unless_llm_answers(gateway_origin: str) -> None:
    """Fail as ``blocked`` when the Responses API model does not answer through the gateway."""
    reason = llm_unreachable_reason(gateway_origin, RESPONSES_API_MODEL)
    if reason:
        pytest.fail(
            f"blocked: model {RESPONSES_API_MODEL} does not answer through the local gateway "
            f"(its upstream provider is unreachable): {reason}",
            pytrace=False,
        )


def tui_diagnostic(tui: dict, what: str) -> str:
    """Why a TUI step failed: what the helper saw, plus the (redacted) end of the screen."""
    return (
        f"{what} (ready placeholder seen: {tui.get('readySeen')}, typing attempts: "
        f"{tui.get('typeAttempts')}, prompt echoed: {tui.get('promptEchoed')}, answer after "
        f"{tui.get('answerAfterMs')} ms)\n{tui['screenAtAnswer'][-1500:]}"
    )


# --- OpenCode database --------------------------------------------------------------------------


def opencode_db(home: CliHome) -> Path:
    return home.path / ".local" / "share" / "opencode" / "opencode.db"


def query_opencode_db(home: CliHome, sql: str, params: tuple = ()) -> list:
    """Rows of a read-only query on the home's OpenCode database."""
    connection = sqlite3.connect(
        f"file:{opencode_db(home).as_posix()}?mode=ro", uri=True
    )
    try:
        return connection.execute(sql, params).fetchall()
    finally:
        connection.close()


def user_texts(home: CliHome, session_id: str) -> list:
    """Texts of the user messages of an OpenCode session, in order."""
    rows = query_opencode_db(
        home,
        "SELECT data FROM session_message WHERE session_id = ? AND type = 'user' ORDER BY seq",
        (session_id,),
    )
    return [json.loads(data).get("text", "") for (data,) in rows]


def age_session_provider(
    home: CliHome, session_id: str, old_provider_id: str, model_id: str
) -> None:
    """Rewrite the stored model of a session and of its assistant turns to ``old_provider_id``."""
    connection = sqlite3.connect(str(opencode_db(home)))
    try:
        connection.execute(
            "UPDATE session_v2 SET model = ? WHERE id = ?",
            (json.dumps({"id": model_id, "providerID": old_provider_id}), session_id),
        )
        for message_id, data in connection.execute(
            "SELECT id, data FROM session_message WHERE session_id = ?", (session_id,)
        ).fetchall():
            aged = re.sub(
                r'"providerID"\s*:\s*"codemie-openai"',
                f'"providerID":"{old_provider_id}"',
                data,
            )
            if aged != data:
                connection.execute(
                    "UPDATE session_message SET data = ? WHERE id = ?",
                    (aged, message_id),
                )
        connection.commit()
    finally:
        connection.close()


# --- scratch folders, git ----------------------------------------------------------------------


def make_workdir(tmp_path_factory, name: str) -> Path:
    workdir = tmp_path_factory.mktemp(name) / "work"
    workdir.mkdir()
    return workdir


def git(workdir: Path, *args: str) -> str:
    """Run ``git`` (fixed identity, no autocrlf) in ``workdir`` and return its stdout."""
    completed = subprocess.run(
        [
            "git",
            "-c",
            "core.autocrlf=false",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "user.name=tc008",
            "-c",
            "user.email=tc008@example.invalid",
            *args,
        ],
        cwd=workdir,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout


# --- finished task runs -------------------------------------------------------------------------


def wait_for_end_metric(home: CliHome, session_id: Optional[str]) -> None:
    """Wait (up to the delivery window) until the session record carries ``endMetricSentAt``."""
    if session_id:
        poll_until(
            lambda: (read_session_record(home, session_id) or {}).get(
                "endMetricSentAt"
            ),
            bool,
            timeout=DELIVERY_WAIT_SECONDS,
            interval=2,
        )


@dataclass
class OldSession:
    """A session made by the harness, then aged to the pre-change provider id."""

    session_id: str
    workdir: Path
    resume: CliResult


@dataclass
class TaskSession:
    """One finished ``codemie-opencode --task`` run."""

    home: CliHome
    workdir: Path
    result: CliResult
    session_id: Optional[str]
    opencode_session_id: Optional[str]

    @property
    def log_lines(self) -> list:
        return session_log_lines(self.home, self.session_id)

    @property
    def metric_deltas(self) -> list:
        return read_json_lines(session_files(self.home, self.session_id).get("metrics"))


def run_task_session(home: CliHome, jwt, workdir: Path, prompt: str) -> TaskSession:
    """One ``--task`` run on the Responses API model, and the sessions it created."""
    known = {session["id"] for session in opencode_sessions(home)}
    result = run_cli_agent(
        home,
        "opencode",
        profile=PROFILE_LOCAL,
        token=jwt,
        cwd=workdir,
        model=RESPONSES_API_MODEL,
        task=prompt,
    )
    ids = codemie_session_ids(home, workdir)
    session_id = ids[-1] if ids else None
    wait_for_end_metric(home, session_id)
    created = [s["id"] for s in opencode_sessions(home) if s["id"] not in known]
    return TaskSession(
        home=home,
        workdir=workdir,
        result=result,
        session_id=session_id,
        opencode_session_id=created[-1] if created else None,
    )


@dataclass
class PromptedSession:
    """One finished ``codemie-opencode --task`` run and what it left behind."""

    home: CliHome
    workdir: Path
    result: CliResult
    session_id: Optional[str]
    new_conversation_ids: Optional[list] = None

    @property
    def record(self) -> Optional[dict]:
        return read_session_record(self.home, self.session_id)

    @property
    def log_lines(self) -> list:
        return session_log_lines(self.home, self.session_id)


def run_prompting_session(
    client, home: CliHome, jwt, workdir: Path, file_content: str, prompt: str
) -> PromptedSession:
    """Run the read-file task once (debug log on) and record the new conversations."""
    (workdir / "notes.txt").write_text(file_content, encoding="utf-8")
    before = read_conversation_ids(client)
    result = run_cli_agent(
        with_debug_logging(home),
        "opencode",
        profile=PROFILE_LOCAL,
        token=jwt,
        cwd=workdir,
        model=RESPONSES_API_MODEL,
        task=prompt,
    )
    ids = codemie_session_ids(home, workdir)
    session = PromptedSession(
        home=home,
        workdir=workdir,
        result=result,
        session_id=ids[-1] if ids else None,
    )
    if session.session_id:
        poll_until(
            lambda: (session.record or {}).get("endMetricSentAt"),
            bool,
            timeout=DELIVERY_WAIT_SECONDS,
            interval=2,
        )
    session.new_conversation_ids = new_conversations_since(client, home, before)
    return session


@dataclass
class V1UpgradedSession(PromptedSession):
    """A prompting run on a database upgraded from v1, with the state recorded before the run."""

    stale_ids: list = field(default_factory=list)
    sessions_before: list = field(default_factory=list)
    v1_counts_before: dict = field(default_factory=dict)

    @property
    def v1_counts_after(self) -> dict:
        return v1_row_counts(self.home)


def v1_stale_ids(home: CliHome) -> list:
    """Ids of the v1 sessions (table ``session``) the home's OpenCode database holds."""
    return sorted(row[0] for row in query_opencode_db(home, "SELECT id FROM session"))


def v1_row_counts(home: CliHome) -> dict:
    """Row count of each OpenCode v1 table (``session``, ``message``, ``part``)."""
    return {
        table: query_opencode_db(home, f"SELECT COUNT(*) FROM {table}")[0][0]
        for table in V1_TABLES
    }


@dataclass
class PromptlessSession:
    """A ``codemie-opencode`` TUI start that was quit without any prompt."""

    home: CliHome
    outcome: dict
    session_id: Optional[str]
    new_conversation_ids: Optional[list] = None

    @property
    def record(self) -> Optional[dict]:
        return read_session_record(self.home, self.session_id)

    @property
    def log_lines(self) -> list:
        return session_log_lines(self.home, self.session_id)


@dataclass
class InteractiveSession:
    """A ``codemie-opencode`` TUI session with one typed prompt, quit with ctrl+d."""

    home: CliHome
    outcome: dict
    session_id: Optional[str]

    @property
    def log_lines(self) -> list:
        return session_log_lines(self.home, self.session_id)


# --- pseudo-terminal (TUI) ----------------------------------------------------------------------


def require_node_pty(code_dir: Path) -> None:
    """Fail as ``blocked`` when the checkout has no pseudo-terminal library."""
    if not (code_dir / "node_modules" / "node-pty").exists():
        pytest.fail(
            f"blocked: no pseudo-terminal library (node-pty) under {code_dir}",
            pytrace=False,
        )


def run_tui_session(
    code_dir: Path,
    home: CliHome,
    jwt,
    workdir: Path,
    spec_file: Path,
    *,
    startup_wait_ms: int,
    quit_keys: list,
    quit_timeout_ms: int,
    prompt: Optional[str] = None,
    answer_pattern: str = "unused",
    answer_timeout_ms: int = 0,
) -> dict:
    """Run ``codemie-opencode`` (no ``--task``) under ``tui_pty_session.mjs``; the helper's outcome.

    The token is scrubbed from the screen texts. A helper that fails or prints nothing is a
    ``blocked`` precondition.
    """
    spec = {
        "file": resolve_executable("codemie-opencode"),
        "args": [
            "--profile",
            PROFILE_LOCAL,
            *tui_jwt_args(jwt),
            "--model",
            RESPONSES_API_MODEL,
        ],
        "cwd": str(workdir),
        "startupWaitMs": startup_wait_ms,
        "prompt": prompt,
        "readyPattern": TUI_READY_PATTERN,
        "readyTimeoutMs": TUI_READY_TIMEOUT_MS,
        "answerPattern": answer_pattern,
        "answerTimeoutMs": answer_timeout_ms,
        "quitKeys": quit_keys,
        "quitTimeoutMs": quit_timeout_ms,
    }
    spec_file.write_text(json.dumps(spec), encoding="utf-8")
    timeout = (
        startup_wait_ms + TUI_READY_TIMEOUT_MS + answer_timeout_ms + quit_timeout_ms
    ) // 1000 + 90
    try:
        completed = subprocess.run(
            ["node", str(TUI_HELPER), str(code_dir), str(spec_file)],
            env=tui_env(home.env, jwt),
            cwd=workdir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(
            f"the pseudo-terminal helper did not finish within {timeout}s; the CLI it started "
            "may still be running",
            pytrace=False,
        )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    if completed.returncode != 0 or not lines:
        pytest.fail(
            f"blocked: the pseudo-terminal helper failed rc={completed.returncode}: "
            f"{redact(completed.stderr[-500:], [str(jwt)])}",
            pytrace=False,
        )
    outcome = json.loads(lines[-1])
    if str(jwt):  # an empty token (preview stand) would match between every character
        for key in ("screenAtAnswer", "screenEnd"):
            if key in outcome:
                outcome[key] = outcome[key].replace(str(jwt), REDACTED)
    return outcome


# --- reasoning effort, Pi MCP -------------------------------------------------------------------


def model_argument(result: CliResult) -> str:
    """The ``--model`` argument of the ``opencode run`` process the CLI started."""
    arguments = result.engine_run_arguments
    assert_that(
        arguments is not None,
        equal_to(True),
        f"no opencode run started: {result.describe()}",
    )
    return argument_after(arguments, "--model")


def require_chat_model(chat_model) -> None:
    if not chat_model:
        pytest.fail(
            "blocked: no chat-completions (low..high) model in the catalog of the account",
            pytrace=False,
        )


def mcp_summary(scratch, cli_code_dir: Path) -> tuple:
    """The CLI's MCP summary for the project, plus the probe run it was read from."""
    probe = run_pi_probe(
        scratch.home, PI_PROBE_HELPER, cli_code_dir, "mcp", scratch.project
    )
    assert_that(probe.returncode, equal_to(0), probe.describe())
    assert_that(
        probe.output, not_(matches_regexp(STACK_TRACE_PATTERN)), probe.describe()
    )
    return last_json_line(probe.stdout), probe


def write_mcp_file(path: Path, servers=None, raw=None) -> None:
    """Write an ``mcp.json`` with ``servers`` (or the ``raw`` text, for a malformed file)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        raw if raw is not None else json.dumps({"mcpServers": servers}),
        encoding="utf-8",
    )


# --- two overlapping sessions of one CLI home -----------------------------------------------------

OVERLAP_OBSERVE_SECONDS = 240
LEFTOVER_WAIT_SECONDS = 20


@dataclass
class OverlappingRun:
    """Two ``codemie-opencode --task`` sessions that ran at the same time from one CLI home.

    ``models`` are the ``--model`` arguments the sessions were started with (``provider/model``
    as the OpenCode engine receives them), ``folders`` the scratch working folders, ``results``
    the finished runs, ``overlap`` what the OS listing showed while both ran and ``left`` what
    the listing still showed after both had exited (see ``cli_process_utils.leftovers``).
    """

    prompt: str
    models: tuple
    folders: tuple
    results: tuple
    overlap: Overlap
    left: dict
    # Argument lists of the ``opencode run`` processes these sessions started, as the engine itself
    # logged them (its real command line; the OS listing may not show ``--model``).
    run_launches: tuple = ()


def model_reference(stored_model) -> Optional[str]:
    """``provider/model`` of a ``session_v2.model`` value (``{"id", "providerID"}``), or None."""
    if not stored_model:
        return None
    if not isinstance(stored_model, dict):
        return str(stored_model)
    provider, model_id = stored_model.get("providerID"), str(stored_model.get("id"))
    if provider and not model_id.startswith(f"{provider}/"):
        return f"{provider}/{model_id}"
    return model_id


def start_together(starters: list) -> list:
    """Call every ``starter`` from its own thread released by one barrier; their results in order."""
    barrier = threading.Barrier(len(starters))
    results: list = [None] * len(starters)
    errors: list = []

    def launch(index: int, starter) -> None:
        try:
            barrier.wait(timeout=30)
            results[index] = starter()
        except BaseException as error:  # re-raised below, in the test thread
            errors.append(error)

    threads = [
        threading.Thread(target=launch, args=(index, starter))
        for index, starter in enumerate(starters)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if errors:
        for process in results:
            if process is not None:
                process.finish(1)
        raise errors[0]
    return results


def stored_model_reference(home: CliHome, session: dict) -> Optional[str]:
    """``provider/model`` the store keeps for an OpenCode session (``sessions_in`` row).

    ``session_v2.model`` when set; OpenCode builds that leave it NULL keep the model on the
    assistant turns (``session_message``), and then the turns must all name the same model.
    """
    stored = model_reference(session["model"])
    if stored:
        return stored
    rows = query_opencode_db(
        home,
        "SELECT data FROM session_message WHERE session_id = ? AND type = 'assistant' ORDER BY seq",
        (session["id"],),
    )
    models = {
        model_reference(json.loads(data).get("model"))
        for (data,) in rows
        if json.loads(data).get("model")
    }
    return models.pop() if len(models) == 1 else None


def run_overlapping_sessions(
    home: CliHome,
    token,
    workroot: Path,
    *,
    cli_models: tuple,
    engine_models: tuple,
    prompt: str,
    label: str,
) -> OverlappingRun:
    """Start two sessions in two fresh scratch folders and observe them from outside.

    ``cli_models`` are the ``--model`` values given to ``codemie-opencode``, ``engine_models`` the
    ``provider/model`` values the OpenCode engine is expected to get. Both sessions are started
    from two threads released by one barrier, before the first listing is taken. The sessions run
    to the end whether or not an overlap was seen, so the next attempt starts from a quiet machine.
    """
    folders = []
    for suffix in ("A", "B"):
        folder = workroot / f"scratch-{suffix}-{label}"
        folder.mkdir(parents=True)
        folders.append(folder)
    launches_before = len(opencode_process_arguments(home))
    started = start_together(
        [
            lambda folder=folder, model=model: start_cli_agent(
                home,
                "opencode",
                profile=PROFILE_LOCAL,
                token=token,
                cwd=folder,
                model=model,
                task=prompt,
            )
            for folder, model in zip(folders, cli_models)
        ]
    )
    try:
        overlap = observe_overlap(
            started[0],
            started[1],
            engine_matches=engine_models,
            timeout=OVERLAP_OBSERVE_SECONDS,
        )
    except BaseException:
        for run in started:  # never leave two real LLM sessions running
            run.finish(0)
        raise
    results = tuple(run.finish(OVERLAP_OBSERVE_SECONDS) for run in started)
    ports = overlap.first.ports | overlap.second.ports
    left = poll_until(
        lambda: leftovers(overlap.seen_pids, ports, os_listing()),
        lambda value: not value["processes"] and not value["ports"],
        timeout=LEFTOVER_WAIT_SECONDS,
        interval=1,
    )
    return OverlappingRun(
        prompt=prompt,
        models=engine_models,
        folders=tuple(folders),
        results=results,
        overlap=overlap,
        left=left,
        run_launches=tuple(
            a
            for a in opencode_process_arguments(home)[launches_before:]
            if a and a[0] == "run"
        ),
    )
