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

"""codemie-opencode-acp: OpenCode v2 in ACP mode over JSON-RPC on stdio.

One agent process is started per module with the generated profile and a real catalog model; it is
driven through ``initialize``, ``session/new``, one real ``session/prompt``, an unknown method and
a stdin close (all in the ``acp_session`` fixture, which only records), and each test asserts its
steps on what was recorded. ``--version``, ``--help``, ``--print-config`` and the start without
any configuration run as their own processes.
"""

import logging
import re

import pytest
from hamcrest import (
    all_of,
    assert_that,
    contains_string,
    empty,
    equal_to,
    greater_than_or_equal_to,
    is_,
    is_not,
    matches_regexp,
    not_,
    starts_with,
)

from codemie_test_harness.tests.test_data.cli_agent_test_data import (
    ACP_COMMAND,
    ACP_HELP_FLAGS,
    ACP_INITIALIZE_ID,
    ACP_METHOD_NOT_FOUND,
    ACP_NEW_SESSION_ID,
    ACP_NO_CONFIG_MARKERS,
    ACP_PRINT_CONFIG_REFUSAL,
    ACP_SESSION_ID_PATTERN,
    ACP_UNKNOWN_METHOD_ID,
    PROFILE_DEFAULT_MODEL,
    STARTUP_NO_CONFIG_WAIT_SECONDS,
    REPLACED_PROVIDER_ID,
    RESPONSES_API_PROVIDER_ID,
)
from codemie_test_harness.tests.utils.cli_acp_utils import (
    ACP_EXIT_TIMEOUT_SECONDS,
    acp_result,
    agent_message_text,
    current_model_values,
    is_json_rpc,
    model_options,
)
from codemie_test_harness.tests.utils.cli_agent_session_utils import (
    blocked_unless,
    fail_unless_launcher_observed,
)
from codemie_test_harness.tests.utils.cli_agent_utils import (
    run_process,
    resolve_executable,
)

# One xdist group: the CLI specs share the local gateway port, the session CLI home and the
# preview SSO credential. They need a built codemie-code checkout, so a gated default run skips them.
pytestmark = [
    pytest.mark.xdist_group("cli_agents"),
    pytest.mark.requires_setting("CODEMIE_CODE_DIR"),
    pytest.mark.usefixtures("acp_real_state_untouched"),
]

VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+\S*")


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 1
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_version_matches_codemie_version(acp_home, acp_project):
    """Steps:
    1. `codemie-opencode-acp --version` exits 0 and prints the CodeMie CLI version, the same as
       `codemie --version`.
    """
    acp = run_process(
        [resolve_executable(ACP_COMMAND), "--version"],
        env=acp_home.env,
        cwd=acp_project,
        timeout=60,
    )
    codemie = run_process(
        [resolve_executable("codemie"), "--version"],
        env=acp_home.env,
        cwd=acp_project,
        timeout=60,
    )

    assert_that(acp.returncode, equal_to(0), acp.describe())
    assert_that(codemie.returncode, equal_to(0), codemie.describe())
    version = VERSION_PATTERN.search(codemie.stdout)
    assert_that(version is not None, is_(True), codemie.describe())
    assert_that(acp.stdout, contains_string(version.group(0)), acp.describe())
    assert_that(
        VERSION_PATTERN.findall(acp.stdout),
        equal_to([version.group(0)]),
        acp.describe(),
    )


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 2
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_help_lists_options_and_acp_description(acp_home, acp_project):
    """Steps:
    2. `codemie-opencode-acp --help` exits 0 and lists `--profile`, `--model`,
       `--reasoning-effort`, `--resume`, `--print-config` and "OpenCode ACP mode for editor
       integration".
    """
    result = run_process(
        [resolve_executable(ACP_COMMAND), "--help"],
        env=acp_home.env,
        cwd=acp_project,
        timeout=60,
    )

    assert_that(result.returncode, equal_to(0), result.describe())
    assert_that(
        result.stdout,
        all_of(*[contains_string(flag) for flag in ACP_HELP_FLAGS]),
        result.describe(),
    )


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 3
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_print_config_is_refused(acp_print_config_run):
    """Steps:
    3. `codemie-opencode-acp --print-config` with the launch flags says
       `--print-config is not supported for OpenCode ACP` (stderr or stdout), prints no
       OpenCode config JSON and returns on its own without hanging. The exit code is only
       logged (observed 1), never asserted.
    Best-effort part: "starts no OpenCode process" is read from OS listings (``SpawnWatch``), so a
    child that lives between two listings is missed; the test only requires that at least one
    listing was taken while the launcher was alive.
    """
    result, watch = acp_print_config_run.result, acp_print_config_run.watch

    logging.getLogger(__name__).warning(
        "TC-009 step 3: --print-config exit code (observation only): %s",
        result.returncode,
    )
    assert_that(
        result.timed_out,
        is_(False),
        f"--print-config did not return on its own within 60s (exit code {result.returncode})\n"
        f"{result.describe()}",
    )
    assert_that(
        result.output,
        contains_string(ACP_PRINT_CONFIG_REFUSAL),
        f"observed exit code {result.returncode}\n{result.describe()}",
    )
    assert_that(result.output, not_(contains_string('"provider"')), result.describe())
    fail_unless_launcher_observed(watch)
    assert_that(
        watch.started(),
        equal_to({}),
        f"--print-config started opencode process(es) ({watch.samples} listings)",
    )


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 4, 5, 6
# note: step 4 allows `initialize` 60 s here (the cold start is included), the case says 20 s
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_initialize_names_opencode_v2_and_stdout_is_json_rpc(acp_session):
    """Steps:
    4. `initialize` is answered within 60 s (the cold start is included; later requests keep
       20 s) with `jsonrpc` 2.0, `id` 1 and a `result`, no `error`.
    5. `result.protocolVersion` is 1, `agentInfo.name` is `OpenCode`, `agentInfo.version` starts
       with `2.`, `agentCapabilities.loadSession` is true.
    6. Every stdout line written so far parses as a JSON-RPC message (no banner or log text).
    """
    response = acp_session.initialize
    result = acp_result(response, "initialize", acp_session)
    assert_that(response["jsonrpc"], equal_to("2.0"))
    assert_that(response["id"], equal_to(ACP_INITIALIZE_ID))

    assert_that(result["protocolVersion"], equal_to(1))
    assert_that(result["agentInfo"]["name"], equal_to("OpenCode"))
    assert_that(result["agentInfo"]["version"], starts_with("2."))
    assert_that(result["agentCapabilities"]["loadSession"], is_(True))

    plain = [
        line for line in acp_session.stdout_after_initialize if not is_json_rpc(line)
    ]
    assert_that(plain, empty(), "stdout lines that are not JSON-RPC")


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 7
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_new_session_returns_session_id(acp_session):
    """Steps:
    7. `session/new` is answered (`id` 2) within 20 s with `result.sessionId` matching
       `^ses_[A-Za-z0-9]+$`.
    """
    result = acp_result(acp_session.new_session, "session/new", acp_session)

    assert_that(acp_session.new_session["id"], equal_to(ACP_NEW_SESSION_ID))
    assert_that(result["sessionId"], matches_regexp(ACP_SESSION_ID_PATTERN))


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 8, 9
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_model_list_uses_codemie_openai_provider_and_catalog_models(
    acp_session, cli_catalog_deployment_names
):
    """Steps:
    8. The `model` select of the `session/new` result has at least one value starting with
       `codemie-openai/` and none starting with `openai/`.
    9. Every `codemie-openai/<id>` value has `<id>` in the stand catalog's deployment names.
    """
    result = acp_result(acp_session.new_session, "session/new", acp_session)
    values = model_options(result)
    prefix = f"{RESPONSES_API_PROVIDER_ID}/"
    responses_models = [v for v in values if v.startswith(prefix)]

    assert_that(
        values, is_not(empty()), f"no `model` select in configOptions: {result}"
    )
    assert_that(
        len(responses_models),
        greater_than_or_equal_to(1),
        f"model values: {values}",
    )
    assert_that(
        [v for v in values if v.startswith(f"{REPLACED_PROVIDER_ID}/")],
        empty(),
        "values with the old provider id",
    )
    outside_catalog = [
        v
        for v in responses_models
        if v[len(prefix) :] not in cli_catalog_deployment_names
    ]
    assert_that(outside_catalog, empty(), "values not in the stand catalog")


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 10, 11
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_prompt_answers_pong_and_ends_turn(acp_session):
    """Steps:
    10. `session/prompt` ends with a `result` whose `stopReason` is `end_turn`; no error
        mentions `Invalid model name` or `model not found`.
    11. The `agent_message_chunk` updates of the session, joined in arrival order, contain
        `pong` (case-insensitive), and at least one arrived before the response.
    """
    response = acp_session.prompt
    assert_that(
        acp_session.session_id is not None,
        is_(True),
        f"no session to prompt: {acp_session.new_session}\n{acp_session.process.describe()}",
    )
    process_text = f"{response}\n{acp_session.process.describe()}".lower()
    assert_that(process_text, not_(contains_string("invalid model name")))
    assert_that(process_text, not_(contains_string("model not found")))
    result = acp_result(response, "session/prompt", acp_session)
    assert_that(result["stopReason"], equal_to("end_turn"))

    answer = agent_message_text(
        acp_session.prompt_notifications, acp_session.session_id
    )
    assert_that(answer.lower(), contains_string("pong"), f"streamed text: {answer!r}")


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 12
# note: assumed expectation of the case (`--model` is honoured under ACP): when the requested
# catalog id does not become the session's current model the test stays red and prints every
# value the agent reported
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_requested_catalog_model_is_the_sessions_current_model(acp_session):
    """Steps:
    12. The session's current model (in the `session/new` result or a later update) ends with
        the requested catalog model id.
    """
    blocked_unless(
        acp_session.model != PROFILE_DEFAULT_MODEL,
        "the requested catalog model equals the profile's default model, so the "
        "requested model cannot be told from the default",
    )
    result = acp_result(acp_session.new_session, "session/new", acp_session)
    notifications = [
        *acp_session.new_session_notifications,
        *acp_session.prompt_notifications,
    ]
    reported = current_model_values(result, notifications)

    assert_that(
        reported,
        is_not(empty()),
        f"the agent reported no current model (requested {acp_session.model!r})",
    )
    wrong = {
        source: value
        for source, value in reported.items()
        if not str(value).endswith(acp_session.model)
    }
    assert_that(
        wrong,
        equal_to({}),
        f"requested {acp_session.model!r}; the agent reports {reported}",
    )


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 13
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_stdout_carries_only_json_rpc_lines(acp_session):
    """Steps:
    13. Every line written to stdout in steps 10 to 12 parses as JSON-RPC (no plain text).
    """
    lines = acp_session.process.transcript
    assert_that(lines, is_not(empty()), acp_session.process.describe())

    assert_that(
        [line[:200] for line in lines if not is_json_rpc(line)],
        empty(),
        "stdout lines that are not JSON-RPC",
    )


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 14
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_unknown_method_gets_method_not_found_and_agent_stays_alive(acp_session):
    """Steps:
    14. An unknown method gets a response (`id` 3) with an `error` whose `code` is -32601, and
        the process is still running afterwards.
    """
    response = acp_session.unknown_method
    assert_that(
        response is not None,
        is_(True),
        f"no response to the unknown method\n{acp_session.process.describe()}",
    )

    assert_that(response["id"], equal_to(ACP_UNKNOWN_METHOD_ID))
    assert_that(response["error"]["code"], equal_to(ACP_METHOD_NOT_FOUND))
    assert_that(acp_session.still_running_after_unknown_method, is_(True))


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 15
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_closing_stdin_ends_the_process_with_exit_zero(acp_session):
    """Steps:
    15. After stdin is closed the process exits on its own within 15 s with exit code 0.
    """
    assert_that(
        acp_session.exit_code,
        equal_to(0),
        f"exit code after closing stdin (None = still running after "
        f"{ACP_EXIT_TIMEOUT_SECONDS}s)\n{acp_session.process.describe()}",
    )


# @case cli_agents_TC_009
# cli_agents_TC_009 coverage: 16
@pytest.mark.cli_agents
@pytest.mark.api
def test_acp_starts_no_session_and_names_whats_missing_without_configuration(
    acp_unconfigured_run,
):
    """Steps:
    16. In an empty home (no credential, no profile), the same start with the Initialize
        request on stdin gets no JSON-RPC response, prints `Configuration incomplete` and
        `Missing:` (naming fields), starts no session, and ends on its own within 15
        seconds without being killed. The exit code is only logged (observed 1), never
        asserted.
    Best-effort part: "starts no OpenCode process" is read from OS listings (``SpawnWatch``), so a
    child that lives between two listings is missed; the test only requires that at least one
    listing was taken while the launcher was alive.
    """
    run = acp_unconfigured_run
    process, watch, output = run.process, run.watch, run.output

    assert_that(
        [line for line in process.transcript if is_json_rpc(line)],
        empty(),
        "JSON-RPC lines in the output",
    )
    assert_that(
        output,
        all_of(*[contains_string(marker) for marker in ACP_NO_CONFIG_MARKERS]),
        process.describe(),
    )
    assert_that(
        output,
        matches_regexp(r"(?s).*Missing:\s*\S+.*"),
        "`Missing:` must name the missing fields\n" + process.describe(),
    )
    logging.getLogger(__name__).warning(
        "TC-009 step 16: exit code (observation only): %s", run.exit_code
    )
    assert_that(
        process.is_running(),
        is_(False),
        f"still running after {STARTUP_NO_CONFIG_WAIT_SECONDS}s (it must end on its "
        f"own)\n{process.describe()}",
    )
    assert_that(
        [m for m in process.transcript if "sessionId" in m],
        empty(),
        f"a session was started (exit code {run.exit_code})",
    )
    fail_unless_launcher_observed(watch)
    assert_that(
        watch.started(),
        equal_to({}),
        f"an opencode process was started ({watch.samples} listings)",
    )
