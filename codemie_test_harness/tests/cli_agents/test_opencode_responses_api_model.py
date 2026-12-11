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

"""codemie-opencode on a Responses API model: provider id, model catalog and unknown model."""

import pytest
from hamcrest import (
    any_of,
    assert_that,
    contains_string,
    empty,
    equal_to,
    has_item,
    is_,
    is_not,
    none,
    not_,
    starts_with,
)

from codemie_test_harness.tests.test_data.cli_agent_test_data import (
    PROMPT_PONG,
    REPLACED_PROVIDER_ID,
    RESPONSES_API_MODEL,
    RESPONSES_API_PROVIDER_ID,
    RESPONSES_API_PROVIDER_NAME,
    UNKNOWN_MODEL,
)
from codemie_test_harness.tests.utils.cli_agent_session_utils import (
    blocked_unless,
    stored_model_reference,
    sessions_in,
)
from codemie_test_harness.tests.utils.cli_agent_utils import (
    argument_after,
    opencode_bundled_model_ids,
    parse_printed_config,
    provider_model_ids,
)
from codemie_test_harness.tests.utils.cli_process_utils import (
    argument_value,
    has_flag,
)


# One xdist group: the CLI specs share the local gateway port, the session CLI home and the
# preview SSO credential. They need a built codemie-code checkout, so a gated default run skips them.
pytestmark = [
    pytest.mark.xdist_group("cli_agents"),
    pytest.mark.requires_setting("CODEMIE_CODE_DIR"),
]


# @case cli_agents_TC_001
# cli_agents_TC_001 coverage: 1-5
# note: step 5 (bundled-only keys) is subsumed by step 4 (catalog membership); kept as a named-cause check
# note: the old step-6 `--standalone` check on this single run is kept below as an extra check; the
# case's step 6 is now 6a-6d (two overlapping sessions), asserted by the tests further down
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.usefixtures("release_workdir_conversations")
def test_opencode_runs_responses_api_model_with_exact_deployment_id(
    opencode_cli, cli_home, cli_workdir, cli_catalog_deployment_names
):
    """Steps:
    1. Run codemie-opencode on the Responses API model: exit 0, stdout has pong.
    2. stdout and stderr of step 1 do not contain `Invalid model name`.
    3. The generated OpenCode config selects `codemie-openai/<exact deployment id>`.
    4. Models under provider `codemie-openai` (named `CodeMie SSO (Responses API)`) are all in
       the CodeMie model catalog.
    5. No key under `codemie-openai` is only in OpenCode's bundled catalog.
    Extra check (old step 6, now covered per session by 6b): the `opencode` process of step 1
    was started with `--standalone`.
    """
    answer = opencode_cli(model=RESPONSES_API_MODEL, task=PROMPT_PONG)

    assert_that(answer.returncode, equal_to(0), answer.describe())
    assert_that(answer.stdout.lower(), contains_string("pong"), answer.describe())

    assert_that(answer.stdout, not_(contains_string("Invalid model name")))
    assert_that(answer.stderr, not_(contains_string("Invalid model name")))

    printed = opencode_cli(model=RESPONSES_API_MODEL, extra_args=["--print-config"])
    assert_that(printed.returncode, equal_to(0), printed.describe())
    config = parse_printed_config(printed.stdout)
    assert_that(
        config["model"],
        equal_to(f"{RESPONSES_API_PROVIDER_ID}/{RESPONSES_API_MODEL}"),
        "selected model reference",
    )
    assert_that(config["model"], is_not(starts_with(f"{REPLACED_PROVIDER_ID}/")))

    listed = provider_model_ids(config, RESPONSES_API_PROVIDER_ID)
    assert_that(
        config["provider"][RESPONSES_API_PROVIDER_ID]["name"],
        equal_to(RESPONSES_API_PROVIDER_NAME),
    )
    assert_that(listed, has_item(RESPONSES_API_MODEL))
    outside_catalog = [m for m in listed if m not in cli_catalog_deployment_names]
    assert_that(outside_catalog, equal_to([]), "models listed but not in the catalog")

    bundled = {
        model_id.split("/", 1)[1]
        for model_id in opencode_bundled_model_ids(cli_home, cli_workdir)
    }
    bundled_only = [
        m for m in listed if m in bundled and m not in cli_catalog_deployment_names
    ]
    assert_that(bundled_only, equal_to([]), "keys only in the bundled catalog")

    run_arguments = answer.engine_run_arguments
    assert_that(run_arguments is not None, is_(True), "no opencode run was started")
    assert_that(run_arguments, has_item("--standalone"))


# @case cli_agents_TC_001
# cli_agents_TC_001 coverage: 7
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.usefixtures("release_workdir_conversations")
@pytest.mark.xfail(strict=True, reason="known bug: unknown-model-not-refused")
def test_opencode_refuses_unknown_model_and_names_it(opencode_cli):
    """Steps:
    7. Run codemie-opencode on an unknown model: exit non-zero, the output names the model
       and there is no pong.
    """
    refused = opencode_cli(model=UNKNOWN_MODEL, task=PROMPT_PONG)

    assert_that(refused.returncode, is_not(equal_to(0)), refused.describe())
    assert_that(refused.output, contains_string(UNKNOWN_MODEL), refused.describe())
    assert_that(
        refused.stdout.lower(), not_(contains_string("pong")), refused.describe()
    )


# @case cli_agents_TC_001
# cli_agents_TC_001 coverage: 6a, 6b
# note: 6a does not read the per-session model (6c verifies it from the stored assistant turns); a
# `--model` argument is checked only where present: in the OS listing of a session's `opencode run`
# process it must be that session's own, in the engine's `cli starting ... args=[...]` log it must be
# one of the two sessions' models (the log line does not name its session); absent = check skipped
# note: if no process of either session shows a listening port, the test fails as `blocked: no
# listening port observable` AFTER the `--standalone` check passed
@pytest.mark.cli_agents
@pytest.mark.api
def test_two_overlapping_sessions_run_standalone_on_own_ports(overlapping_sessions):
    """Steps:
    6a. Two sessions started at the same time (Responses API model in scratch-A, chat model in
        scratch-B) each have an `opencode run` process alive in one OS process listing, in two
        separate process trees, each with `--standalone`; a `--model` argument, where shown, is the
        session's own and never the other's; both commands exit with 0.
    6b. The engine process of each session has `--standalone` and listens on its own TCP port;
        the two ports differ.
    """
    run = overlapping_sessions
    first, second = run.overlap.first, run.overlap.second

    assert_that(
        [result.returncode for result in run.results],
        equal_to([0, 0]),
        "\n".join(result.describe() for result in run.results),
    )

    # Each session's `opencode run` was found under its own `codemie-opencode` start (the observer
    # walks the tree of each start), so the two trees share no engine process.
    assert_that(first.engine_pids, is_not(empty()), "no engine process of session A")
    assert_that(second.engine_pids, is_not(empty()), "no engine process of session B")
    assert_that(
        first.engine_pids & second.engine_pids,
        equal_to(set()),
        "one engine process seen in both session trees",
    )

    assert_that(
        has_flag(first.engine_args, "--standalone"), is_(True), first.engine_args
    )
    assert_that(
        has_flag(second.engine_args, "--standalone"), is_(True), second.engine_args
    )

    blocked_unless(
        first.ports or second.ports,
        "no listening port observable: the OS listing shows no listening TCP port "
        f"for either engine process (pids {sorted(first.engine_pids)} and "
        f"{sorted(second.engine_pids)}); --standalone check passed",
    )
    assert_that(first.ports, is_not(empty()), "session A engine listens on no TCP port")
    assert_that(
        second.ports, is_not(empty()), "session B engine listens on no TCP port"
    )
    assert_that(
        first.ports & second.ports,
        equal_to(set()),
        f"ports of A {sorted(first.ports)} and B {sorted(second.ports)} overlap",
    )

    # `--model`, only where present: the OS listing is per session (must be its own, never the
    # other's); the engine launch log is not, so each logged value must be one of the two models.
    wrong_model = {
        label: shown
        for label, engine, own in (
            ("A", first, run.models[0]),
            ("B", second, run.models[1]),
        )
        for shown in [argument_value(engine.engine_args, "--model")]
        if shown not in (None, own)
    }
    assert_that(
        wrong_model,
        equal_to({}),
        "--model in the OS listing of a session is not the session's own",
    )
    logged = {
        argument_after(launch, "--model")
        for launch in run.run_launches
        if argument_after(launch, "--model")
    }
    assert_that(
        logged - set(run.models),
        equal_to(set()),
        "an engine launch log shows a --model of neither session",
    )


# @case cli_agents_TC_001
# cli_agents_TC_001 coverage: 6c
# note: stored model = the `model` of the session's assistant turns in `session_message` (one model only);
# the `--model` argument is compared only where the OS listing shows it for the session;
# "output shows the other's model" is read as the other session's model id appearing in this session's stdout
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.parametrize("index", [0, 1], ids=["session_A", "session_B"])
def test_overlapping_sessions_each_show_only_their_own_model(
    overlapping_sessions, cli_home, index
):
    """Steps:
    6c. Session A: its assistant turns name one model only, `codemie-openai/<responses model>`
        (and its `--model` argument, where shown, is the same); stdout is a non-empty paragraph.
        Session B: the same with `codemie-proxy/<chat model>`. Neither session shows the other's
        model in its stored turns, output or (where shown) `--model` argument.
    """
    run = overlapping_sessions
    expected, other = run.models[index], run.models[1 - index]
    result, folder = run.results[index], run.folders[index]
    engine = (run.overlap.first, run.overlap.second)[index]
    label = "AB"[index]
    stored = sessions_in(cli_home, folder)
    assert_that(len(stored), equal_to(1), f"session rows of scratch-{label}: {stored}")
    stored_model = stored_model_reference(cli_home, stored[0])
    # Only where the OS listing shows `--model` for this session's `opencode run`.
    argument = argument_value(engine.engine_args, "--model")
    other_id = other.split("/", 1)[1]

    assert_that(
        argument, any_of(none(), equal_to(expected)), f"--model of session {label}"
    )
    assert_that(stored_model, equal_to(expected), f"stored model of session {label}")
    assert_that(len(result.stdout.strip()), is_not(equal_to(0)), result.describe())
    assert_that(argument or "", not_(contains_string(other_id)))
    assert_that(stored_model, not_(contains_string(other_id)))
    assert_that(
        result.stdout,
        not_(contains_string(other_id)),
        f"stdout of session {label} shows the other session's model",
    )


# @case cli_agents_TC_001
# cli_agents_TC_001 coverage: 6d
# note: "no opencode process of this case remains" is read from the OS listing as: no OpenCode
# engine process seen in either session's tree (or a child of one) is alive, and no port seen in 6b listens
@pytest.mark.cli_agents
@pytest.mark.api
def test_no_opencode_server_left_after_overlapping_sessions_exit(overlapping_sessions):
    """Steps:
    6d. After both sessions exit, no `opencode` process of this case is left and the ports seen
        in 6b are no longer listening.
    """
    left = overlapping_sessions.left
    assert_that(left["processes"], equal_to([]), "opencode processes left running")
    assert_that(left["ports"], equal_to({}), "ports still listening")
