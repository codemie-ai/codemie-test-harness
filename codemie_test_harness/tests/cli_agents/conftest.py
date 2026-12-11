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

"""Fixtures for the CodeMie CLI agent specs.

With ``CLI_STAND=preview`` the specs run against the deployed preview stand instead (see
``cli_preview_utils``): no gateway, no JWT, no harness client; the CLI signs in with a copied
SSO credential and the catalog is read by the CLI's own code.

Session scope: the local gateway, the test account's JWT, the model catalog and a test-owned CLI
home (generated profiles + the stored JWT credential). The user's own ``~/.codemie`` is never
touched. Function scope: an empty scratch working folder and a runner bound to all of the above.

The fixtures of the individual specs (the ACP session, the TC-001 overlapping sessions, the
TC-003 prompting / TUI sessions, the TC-008 sessions) live below,
after the shared ones; the specs hold only their test bodies and the constants they assert on.
"""

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import pytest

from hamcrest import assert_that, empty, equal_to, is_not

from codemie_test_harness.tests.test_data.cli_agent_test_data import (
    ACP_COMMAND,
    ACP_INITIALIZE_ID,
    ACP_INITIALIZE_PARAMS,
    ACP_NEW_SESSION_ID,
    ACP_NO_ANALYTICS_REPORT,
    ACP_PROMPT_ID,
    ACP_UNKNOWN_METHOD,
    ACP_UNKNOWN_METHOD_ID,
    BIG_FILE_LINES,
    CHAT_MODEL_BASE_NAME,
    CHAT_PROVIDER_ID,
    COMPACTION_PROMPT,
    COMPACTION_RESERVED_TOKENS,
    EDIT_FILE,
    EDIT_ORIGINAL,
    EDIT_PROMPT,
    NEVER_ON_SCREEN,
    NOTES_FILE_CONTENT,
    NOTES_PROMPT,
    OLD_PROVIDER_ID,
    OVERLAP_PROMPT,
    OVERLAP_RETRY_PROMPT,
    PREVIEW_CATALOG_HELPER,
    PROFILE_LOCAL,
    PROMPT_PONG,
    PROMPTLESS_SETTLE_SECONDS,
    STARTUP_NO_CONFIG_WAIT_SECONDS,
    REMEMBER_PROMPT,
    RESPONSES_API_MODEL,
    RESPONSES_API_PROVIDER_ID,
    RESUME_PROMPT,
    SESSION_BLOCKED,
    STALE_V1_PROMPT,
    STORE_JWT_HELPER,
    TUI_ANSWER_PATTERN,
    TUI_ANSWER_TIMEOUT_MS,
    TUI_PROMPT,
    TUI_QUIT_KEYS,
    TUI_QUIT_TIMEOUT_MS,
    TUI_STARTUP_WAIT_MS,
    TUI_TURN_WINDOW_MS,
)
from codemie_test_harness.tests.utils.base_utils import poll_until
from codemie_test_harness.tests.utils.cli_acp_utils import (
    ACP_EXIT_TIMEOUT_SECONDS,
    ACP_INITIALIZE_TIMEOUT_SECONDS,
    ACP_PROMPT_TIMEOUT_SECONDS,
    ACP_REQUEST_TIMEOUT_SECONDS,
    AcpPrintConfigRun,
    AcpProcess,
    AcpSession,
    AcpUnconfiguredRun,
    rpc_request,
)
from codemie_test_harness.tests.utils.cli_agent_utils import (
    CLI_COMMANDS,
    CliHome,
    CliResult,
    Secret,
    build_v1_upgraded_opencode_db,
    StartedProcess,
    cli_agent_command,
    codemie_session_ids,
    create_cli_home,
    gateway_profile,
    mark_workspace_migrated,
    opencode_process_arguments,
    opencode_sessions,
    resolve_cli_code_dir,
    resolve_executable,
    run_cli_agent,
    session_folder_listing,
    snapshot_tree,
    store_jwt_credential,
    with_debug_logging,
    write_profiles,
)
from codemie_test_harness.tests.utils.cli_agent_session_utils import (
    InteractiveSession,
    OldSession,
    OverlappingRun,
    PromptlessSession,
    TaskSession,
    V1UpgradedSession,
    age_session_provider,
    new_conversations_since,
    fail_unless_llm_answers,
    git,
    make_workdir,
    release_acp_conversation,
    read_conversation_ids,
    release_conversations,
    require_chat_model,
    require_node_pty,
    run_overlapping_sessions,
    run_prompting_session,
    run_task_session,
    run_tui_session,
    v1_row_counts,
    v1_stale_ids,
)
from codemie_test_harness.tests.utils.cli_process_utils import SpawnWatch
from codemie_test_harness.tests.utils.cli_gateway_utils import (
    LocalGateway,
    is_port_answering,
)
from codemie_test_harness.tests.utils.cli_preview_utils import (
    BLOCKED_NO_CLIENT,
    NoHarnessClient,
    PreviewStand,
    is_preview_stand,
    read_preview_catalog,
)
from codemie_test_harness.tests.utils.client_factory import get_client
from codemie_test_harness.tests.utils.credentials_manager import CredentialsManager


@pytest.fixture(scope="session")
def cli_client():
    """SDK client of the harness account (preview stand: a stub that fails as ``blocked``)."""
    if is_preview_stand():
        return NoHarnessClient()
    return get_client()


@pytest.fixture(scope="session")
def analytics_utils(request):
    """Analytics utility; on the preview stand it needs a harness client that does not exist."""
    if is_preview_stand():
        pytest.fail(BLOCKED_NO_CLIENT, pytrace=False)
    from codemie_test_harness.tests.utils.analytics_utils import AnalyticsUtils

    return AnalyticsUtils(request.getfixturevalue("client"))


@pytest.fixture(scope="session")
def cli_jwt(cli_client) -> Secret:
    """The account's JWT, as a string that never shows in a repr or a report.

    Preview stand: empty (the CLI signs in with the copied SSO credential, no ``--jwt-token``).
    """
    if is_preview_stand():
        return Secret("")
    return Secret(cli_client.token)


@pytest.fixture(scope="session")
def cli_model_catalog(tmp_path_factory, cli_code_dir, request) -> list:
    """The CodeMie model catalog of the test account (``GET /v1/llm_models``).

    Preview stand: read by the CLI's own catalog code in a throw-away home that holds a copy of
    the SSO credential.
    """
    if not is_preview_stand():
        return request.getfixturevalue("cli_client").llms.list()
    root = tmp_path_factory.mktemp("cli_catalog")
    try:
        home = create_cli_home(root)
        return read_preview_catalog(home, PREVIEW_CATALOG_HELPER, cli_code_dir)
    finally:
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="session")
def cli_catalog_deployment_names(cli_model_catalog) -> set:
    return {model.deployment_name for model in cli_model_catalog}


def _deployment_name(catalog: list, base_name: str) -> Optional[str]:
    return next((m.deployment_name for m in catalog if m.base_name == base_name), None)


@pytest.fixture(scope="session")
def cli_chat_model(cli_model_catalog) -> Optional[str]:
    """Deployment id of a chat-completions (low..high) model that answers locally."""
    return _deployment_name(cli_model_catalog, CHAT_MODEL_BASE_NAME)


@pytest.fixture(scope="session")
def required_chat_model(cli_chat_model) -> str:
    """The chat-completions model; a stand without one blocks the test as an error of this fixture
    (inside a strict-xfail test body the same failure would read as the expected failure)."""
    require_chat_model(cli_chat_model)
    return cli_chat_model


@pytest.fixture(scope="session")
def cli_gateway():
    """Local gateway in front of the backend and LiteLLM (see ``cli_gateway_utils``).

    Started only when nothing answers on its port, and stopped only when this session started it.
    Preview stand: no gateway is started; the stand's origin is returned as ``base_url``.
    """
    if is_preview_stand():
        yield PreviewStand()
        return
    port = int(CredentialsManager.get_parameter("CLI_GATEWAY_PORT", "8090"))
    backend_port = urlparse(CredentialsManager.get_parameter("CODEMIE_API_DOMAIN")).port
    gateway = LocalGateway(port=port, backend_port=backend_port or 8080)
    started_here = False
    if not is_port_answering("127.0.0.1", port):
        try:
            gateway.start()
            started_here = True
        except OSError:
            pass  # another worker started it between the check and the bind
    yield gateway
    if started_here:
        gateway.stop()


@pytest.fixture(scope="session")
def cli_installed():
    """The CLI executables and Node must be present; a missing one is a setup failure."""
    missing = [
        name
        for name in (*CLI_COMMANDS.values(), "opencode", "node")
        if resolve_executable(name) is None
    ]
    if missing:
        pytest.fail(f"CLI prerequisites missing from PATH: {', '.join(missing)}")


def _build_cli_home(root: Path, cli_gateway, cli_jwt, cli_code_dir) -> CliHome:
    """A CLI home under ``root`` with the generated profiles and the stored JWT credential."""
    home = create_cli_home(root)
    origin = cli_gateway.base_url
    write_profiles(
        home,
        {
            PROFILE_LOCAL: gateway_profile(origin),
        },
        active=PROFILE_LOCAL,
    )
    mark_workspace_migrated(
        home
    )  # see its docstring: TUI specs must not meet the project picker
    stored = store_jwt_credential(home, STORE_JWT_HELPER, cli_code_dir, origin, cli_jwt)
    assert stored.returncode == 0, (
        f"storing the JWT credential failed: {stored.describe()}"
    )
    return home


@pytest.fixture(scope="session")
def cli_home(
    tmp_path_factory,
    cli_installed,
    cli_gateway,
    cli_jwt,
    cli_code_dir,
) -> CliHome:
    """Test-owned CLI home with the generated profiles and the stored JWT credential."""
    home = _build_cli_home(
        tmp_path_factory.mktemp("cli_agents"),
        cli_gateway,
        cli_jwt,
        cli_code_dir,
    )
    yield home
    shutil.rmtree(home.path.parent, ignore_errors=True)


@pytest.fixture
def cli_workdir(tmp_path) -> Path:
    """Empty scratch working folder of one test."""
    work = tmp_path / "work"
    work.mkdir()
    yield work
    shutil.rmtree(work, ignore_errors=True)


def _opencode_runner(home: CliHome, jwt, workdir: Path):
    """Callable running ``codemie-opencode`` in ``home`` and ``workdir``.

    The result carries the arguments of the OpenCode processes that run started.
    """

    def run(*, profile: str = PROFILE_LOCAL, **kwargs) -> CliResult:
        before = len(opencode_process_arguments(home))
        result = run_cli_agent(
            home,
            "opencode",
            profile=profile,
            token=jwt,
            cwd=workdir,
            **kwargs,
        )
        result.engine_launches = opencode_process_arguments(home)[before:]
        return result

    return run


@pytest.fixture
def opencode_cli(cli_home, cli_jwt, cli_workdir):
    """Callable running ``codemie-opencode`` in the test-owned home and scratch folder.

    The result carries the arguments of the OpenCode processes that run started.
    """
    return _opencode_runner(cli_home, cli_jwt, cli_workdir)


@pytest.fixture(scope="session")
def cli_code_dir() -> Path:
    """The built codemie-code repo the helpers load ``dist/`` from."""
    return resolve_cli_code_dir()


@pytest.fixture(scope="module")
def llm_answers(cli_gateway):
    """The Responses API model must answer through the gateway; otherwise the run is blocked."""
    fail_unless_llm_answers(cli_gateway.base_url)


@dataclass
class PiScratch:
    """A scratch home (``home-tc...``) and project folder for codemie-pi specs that need no gateway."""

    home: CliHome
    project: Path


@pytest.fixture
def pi_scratch(tmp_path, cli_installed) -> PiScratch:
    """Fresh test-owned home and project folder; the real ``~/.pi`` must come out untouched."""
    real_pi_dir = Path.home() / ".pi"
    before = snapshot_tree(real_pi_dir)
    home = create_cli_home(tmp_path / "home")
    project = tmp_path / "project"
    project.mkdir()
    yield PiScratch(home=home, project=project)
    after = snapshot_tree(real_pi_dir)
    shutil.rmtree(tmp_path / "home", ignore_errors=True)
    shutil.rmtree(project, ignore_errors=True)
    assert after == before, "the real ~/.pi was modified by the spec"


# --- TC-009: codemie-opencode-acp (test_opencode_acp) ----------------------------------------------


@pytest.fixture(scope="module")
def acp_home(
    tmp_path_factory, cli_installed, cli_gateway, cli_jwt, cli_code_dir
) -> CliHome:
    """Test-owned home (`home-tc009`) with the generated profile and the stored credential."""
    root = tmp_path_factory.mktemp("tc009")
    home = _build_cli_home(root, cli_gateway, cli_jwt, cli_code_dir)
    yield home
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="module")
def acp_project(tmp_path_factory) -> Path:
    """Empty scratch project folder (`proj-tc009`)."""
    project = tmp_path_factory.mktemp("proj-tc009")
    yield project
    shutil.rmtree(project, ignore_errors=True)


@pytest.fixture(scope="module")
def acp_real_state_untouched():
    """Teardown check: neither the real `~/.codemie` nor `CLI_PREVIEW_HOME` was modified.

    Not autouse here (this conftest serves every CLI spec): ``test_opencode_acp`` applies it to
    its module with ``pytest.mark.usefixtures``.
    """
    watched = [Path.home() / ".codemie"]
    preview_home = CredentialsManager.get_parameter("CLI_PREVIEW_HOME", "")
    if preview_home:
        watched.append(Path(preview_home) / ".codemie")
    before = {path: snapshot_tree(path) for path in watched}
    yield
    changed = [str(path) for path in watched if snapshot_tree(path) != before[path]]
    assert_that(changed, empty(), "state folders modified during the spec")


@pytest.fixture
def acp_print_config_run(
    acp_home, acp_project, cli_jwt, required_chat_model
) -> AcpPrintConfigRun:
    """``--print-config`` run to its end (60 s at most) while the OS process listing is watched."""
    command = cli_agent_command(
        "opencode-acp",
        profile=PROFILE_LOCAL,
        token=cli_jwt,
        model=required_chat_model,
        extra_args=[ACP_NO_ANALYTICS_REPORT, "--print-config"],
    )
    watch = SpawnWatch()
    started = StartedProcess(
        command, env=acp_home.env, cwd=acp_project, secrets=[cli_jwt]
    )
    watch.watch(started.pid, started.is_running, timeout=60)
    return AcpPrintConfigRun(result=started.finish(60), watch=watch)


@pytest.fixture
def acp_unconfigured_run(tmp_path_factory, cli_installed) -> AcpUnconfiguredRun:
    """The agent in an empty home (no credential, no profile) given ``initialize``, run to its end."""
    root = tmp_path_factory.mktemp("tc009_empty")
    project = root / "proj"
    project.mkdir()
    watch = SpawnWatch()
    process = AcpProcess(
        [resolve_executable(ACP_COMMAND), ACP_NO_ANALYTICS_REPORT],
        env=create_cli_home(root).env,
        cwd=project,
    )
    try:
        process.send_if_running(
            rpc_request(ACP_INITIALIZE_ID, "initialize", ACP_INITIALIZE_PARAMS)
        )
        watch.watch(
            process.process.pid, process.is_running, STARTUP_NO_CONFIG_WAIT_SECONDS
        )
        yield AcpUnconfiguredRun(
            process=process,
            watch=watch,
            exit_code=process.wait(STARTUP_NO_CONFIG_WAIT_SECONDS),
        )
    finally:
        process.stop()
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="module")
def acp_session(
    request, acp_home, acp_project, cli_jwt, cli_chat_model, cli_code_dir
) -> AcpSession:
    """Drive one agent process through steps 4-15 and record what came back (no assertions)."""
    require_chat_model(cli_chat_model)
    command = cli_agent_command(
        "opencode-acp",
        profile=PROFILE_LOCAL,
        token=cli_jwt,
        model=cli_chat_model,
        extra_args=[ACP_NO_ANALYTICS_REPORT],
    )
    process = AcpProcess(command, env=acp_home.env, cwd=acp_project, secrets=[cli_jwt])
    session = AcpSession(process=process, model=cli_chat_model, project=acp_project)
    try:
        session.initialize, _ = process.request(
            rpc_request(ACP_INITIALIZE_ID, "initialize", ACP_INITIALIZE_PARAMS),
            ACP_INITIALIZE_TIMEOUT_SECONDS,  # first request: includes the cold start
        )
        session.stdout_after_initialize = list(process.transcript)
        if session.initialize is not None:
            session.new_session, session.new_session_notifications = process.request(
                rpc_request(
                    ACP_NEW_SESSION_ID,
                    "session/new",
                    {"cwd": str(acp_project), "mcpServers": []},
                ),
                ACP_REQUEST_TIMEOUT_SECONDS,
            )
        if session.session_id:
            session.prompt, session.prompt_notifications = process.request(
                rpc_request(
                    ACP_PROMPT_ID,
                    "session/prompt",
                    {
                        "sessionId": session.session_id,
                        "prompt": [{"type": "text", "text": PROMPT_PONG}],
                    },
                ),
                ACP_PROMPT_TIMEOUT_SECONDS,
            )
        if process.is_running():
            session.unknown_method, _ = process.request(
                rpc_request(ACP_UNKNOWN_METHOD_ID, ACP_UNKNOWN_METHOD, {}),
                ACP_REQUEST_TIMEOUT_SECONDS,
            )
            session.still_running_after_unknown_method = process.is_running()
            process.close_stdin()
            session.exit_code = process.wait(ACP_EXIT_TIMEOUT_SECONDS)
        yield session
    finally:
        process.stop()
        release_acp_conversation(request, session.session_id)


# --- TC-001: Responses API model (test_opencode_responses_api_model) ------------------------------


@pytest.fixture
def release_workdir_conversations(request, cli_home, cli_workdir):
    """Report (preview) or delete (local) the conversations the test left in its scratch folder.

    Depends on ``cli_workdir`` so it tears down before the folder is removed.
    """
    yield
    release_conversations(request, cli_home, request.node.name, [cli_workdir])


@pytest.fixture(scope="module")
def overlapping_sessions(
    request, cli_home, cli_jwt, cli_chat_model, tmp_path_factory
) -> OverlappingRun:
    """Step 6a: two sessions, started one right after the other, seen alive at the same time.

    Session A runs the Responses API model, session B the catalog chat model, in two scratch
    folders of one CLI home. Overlap is observed in the OS process listing, not assumed from
    timing; with no overlap the sessions are run once more with a much longer prompt, and with
    still none every test of 6a-6d fails as blocked (never passes).
    """
    require_chat_model(cli_chat_model)
    cli_models = (RESPONSES_API_MODEL, cli_chat_model)
    engine_models = (
        f"{RESPONSES_API_PROVIDER_ID}/{RESPONSES_API_MODEL}",
        f"{CHAT_PROVIDER_ID}/{cli_chat_model}",
    )
    workroot = tmp_path_factory.mktemp("tc001_overlap")
    attempts = []
    folders = []  # scratch folders of every attempt: each attempt's sessions leave conversations
    try:
        for label, prompt in (("1", OVERLAP_PROMPT), ("2", OVERLAP_RETRY_PROMPT)):
            run = run_overlapping_sessions(
                cli_home,
                cli_jwt,
                workroot,
                cli_models=cli_models,
                engine_models=engine_models,
                prompt=prompt,
                label=label,
            )
            folders.extend(run.folders)
            if run.overlap.achieved:
                yield run
                return
            attempts.append(
                f"prompt {prompt[:40]!r}: {run.overlap.listings} listings, "
                f"A rc={run.results[0].returncode}, B rc={run.results[1].returncode}; "
                f"A: {run.results[0].describe()[:600]} B: {run.results[1].describe()[:600]}"
            )
        pytest.fail(
            f"{SESSION_BLOCKED}: no listing held an `opencode run` process of each session "
            f"after two attempts: {' | '.join(attempts)}",
            pytrace=False,
        )
    finally:
        try:
            release_conversations(
                request, cli_home, "TC-001 overlapping sessions", folders
            )
        finally:
            shutil.rmtree(workroot, ignore_errors=True)


# --- TC-003: OpenCode v2 session sync (test_opencode_v2_session_sync) -----------------------------


@pytest.fixture(scope="module")
def prompted(request, cli_client, cli_home, cli_jwt, llm_answers, tmp_path_factory):
    workdir = tmp_path_factory.mktemp("tc003_prompted") / "work"
    workdir.mkdir()
    try:
        yield run_prompting_session(
            cli_client, cli_home, cli_jwt, workdir, NOTES_FILE_CONTENT, NOTES_PROMPT
        )
    finally:
        release_conversations(request, cli_home, "TC-003 prompted session", [workdir])
        shutil.rmtree(workdir.parent, ignore_errors=True)


@pytest.fixture(scope="module")
def prompted_on_v1_database(
    request,
    cli_client,
    cli_gateway,
    cli_jwt,
    cli_code_dir,
    llm_answers,
    tmp_path_factory,
):
    """A prompting session in a home whose OpenCode database was upgraded from v1."""
    root = tmp_path_factory.mktemp("tc003_v1")
    home = _build_cli_home(root, cli_gateway, cli_jwt, cli_code_dir)
    workdir = root / "work"
    workdir.mkdir()
    try:
        build_v1_upgraded_opencode_db(home, workdir, STALE_V1_PROMPT)
        stale_ids = v1_stale_ids(home)
        counts_before = v1_row_counts(home)
        sessions_before = session_folder_listing(home)
        run = run_prompting_session(
            cli_client, home, cli_jwt, workdir, NOTES_FILE_CONTENT, NOTES_PROMPT
        )
        yield V1UpgradedSession(
            home=run.home,
            workdir=run.workdir,
            result=run.result,
            session_id=run.session_id,
            new_conversation_ids=run.new_conversation_ids,
            stale_ids=stale_ids,
            sessions_before=sessions_before,
            v1_counts_before=counts_before,
        )
    finally:
        release_conversations(request, home, "TC-003 v1-upgraded session", [workdir])
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="module")
def promptless(request, cli_client, cli_home, cli_jwt, cli_code_dir, tmp_path_factory):
    """Start the interactive TUI, type nothing, quit with ctrl+d (pseudo-terminal)."""
    require_node_pty(cli_code_dir)
    root = tmp_path_factory.mktemp("tc003_promptless")
    workdir = root / "work"
    workdir.mkdir()
    home = with_debug_logging(cli_home)
    before = read_conversation_ids(cli_client)
    try:
        outcome = run_tui_session(
            cli_code_dir,
            home,
            cli_jwt,
            workdir,
            root / "tui-spec.json",
            startup_wait_ms=TUI_STARTUP_WAIT_MS,
            quit_keys=TUI_QUIT_KEYS,
            quit_timeout_ms=TUI_QUIT_TIMEOUT_MS,
        )
        ids = codemie_session_ids(home, workdir)
        session = PromptlessSession(
            home=home,
            outcome=outcome,
            session_id=ids[-1] if ids else None,
        )
        # Give metrics and conversation sync the same window a prompting session gets.
        if session.session_id:
            poll_until(
                lambda: (session.record or {}).get("endMetricSentAt"),
                bool,
                timeout=PROMPTLESS_SETTLE_SECONDS,
                interval=2,
            )
        session.new_conversation_ids = new_conversations_since(cli_client, home, before)
        yield session
    finally:
        release_conversations(request, home, "TC-003 promptless session", [workdir])
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="module")
def interactive(
    request, cli_client, cli_home, cli_jwt, cli_code_dir, llm_answers, tmp_path_factory
):
    """Start the interactive TUI, type a prompt, let the turn finish, quit with ctrl+d."""
    require_node_pty(cli_code_dir)
    root = tmp_path_factory.mktemp("tc003_interactive")
    workdir = root / "work"
    workdir.mkdir()
    home = with_debug_logging(cli_home)
    try:
        outcome = run_tui_session(
            cli_code_dir,
            home,
            cli_jwt,
            workdir,
            root / "tui-spec.json",
            startup_wait_ms=TUI_STARTUP_WAIT_MS,
            prompt=TUI_PROMPT,
            answer_pattern=NEVER_ON_SCREEN,
            answer_timeout_ms=TUI_TURN_WINDOW_MS,
            quit_keys=TUI_QUIT_KEYS,
            quit_timeout_ms=TUI_QUIT_TIMEOUT_MS,
        )
        ids = codemie_session_ids(home, workdir)
        yield InteractiveSession(
            home=home, outcome=outcome, session_id=ids[-1] if ids else None
        )
    finally:
        release_conversations(request, home, "TC-003 interactive session", [workdir])
        shutil.rmtree(root, ignore_errors=True)


# --- TC-008: areas the ticket calls not verified (test_opencode_unverified_areas) -----------------


@pytest.fixture(scope="module")
def tc8_home(
    tmp_path_factory, cli_installed, cli_gateway, cli_jwt, cli_code_dir
) -> CliHome:
    """Module-owned CLI home: its OpenCode database holds only this module's sessions."""
    root = tmp_path_factory.mktemp("tc008")
    home = _build_cli_home(root, cli_gateway, cli_jwt, cli_code_dir)
    yield home
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="module")
def tc8_conversation_cleanup(request, tc8_home):
    """Delete (local) or print (preview) the conversations of the TC-008 module home.

    Not autouse here: ``test_opencode_unverified_areas`` applies it with ``pytest.mark.usefixtures``.
    """
    yield
    release_conversations(request, tc8_home, "the TC-008 sessions")


@pytest.fixture(scope="module")
def old_session(tc8_home, cli_jwt, llm_answers, tmp_path_factory) -> OldSession:
    """`remember the word kiwi` on the Responses API model, stored under provider `openai`.

    Before this change OpenCode stored the Responses API model under `openai`; the run is made
    on today's provider and the stored model of the session and of its assistant turns is
    rewritten to the old reference. Then the resume of step 1 runs once.
    """
    workdir = make_workdir(tmp_path_factory, "tc008_resume")
    created = run_cli_agent(
        tc8_home,
        "opencode",
        profile=PROFILE_LOCAL,
        token=cli_jwt,
        cwd=workdir,
        model=RESPONSES_API_MODEL,
        task=REMEMBER_PROMPT,
    )
    assert_that(created.returncode, equal_to(0), created.describe())
    sessions = opencode_sessions(tc8_home)
    assert_that(sessions, is_not(equal_to([])), "the session of the fixture run")
    session_id = sessions[-1]["id"]
    age_session_provider(tc8_home, session_id, OLD_PROVIDER_ID, RESPONSES_API_MODEL)

    resume = run_cli_agent(
        tc8_home,
        "opencode",
        profile=PROFILE_LOCAL,
        token=cli_jwt,
        cwd=workdir,
        model=RESPONSES_API_MODEL,
        task=RESUME_PROMPT,
        extra_args=["--resume", session_id],
    )
    yield OldSession(session_id=session_id, workdir=workdir, resume=resume)
    shutil.rmtree(workdir.parent, ignore_errors=True)


@pytest.fixture(scope="module")
def compacted(tc8_home, cli_jwt, llm_answers, tmp_path_factory) -> TaskSession:
    workdir = make_workdir(tmp_path_factory, "tc008_compaction")
    (workdir / "opencode.json").write_text(
        json.dumps(
            {"compaction": {"auto": True, "reserved": COMPACTION_RESERVED_TOKENS}}
        ),
        encoding="utf-8",
    )
    (workdir / "big.txt").write_text(
        "\n".join(
            f"line {i}: the quick brown fox jumps over the lazy dog {i * 7919}"
            for i in range(BIG_FILE_LINES)
        ),
        encoding="utf-8",
    )
    # the hook log needs the CLI debug log
    yield run_task_session(
        with_debug_logging(tc8_home), cli_jwt, workdir, COMPACTION_PROMPT
    )
    shutil.rmtree(workdir.parent, ignore_errors=True)


@pytest.fixture(scope="module")
def edited(tc8_home, cli_jwt, llm_answers, tmp_path_factory) -> TaskSession:
    workdir = make_workdir(tmp_path_factory, "tc008_edit")
    (workdir / EDIT_FILE).write_bytes(EDIT_ORIGINAL)
    git(workdir, "init")
    git(workdir, "add", EDIT_FILE)
    git(workdir, "commit", "-m", "original")
    session = run_task_session(tc8_home, cli_jwt, workdir, EDIT_PROMPT)
    yield session
    shutil.rmtree(workdir.parent, ignore_errors=True)


@pytest.fixture(scope="module")
def tui(tc8_home, cli_jwt, cli_code_dir, llm_answers, tmp_path_factory) -> dict:
    """The interactive start under a pseudo-terminal: startup wait, one prompt, the quit keys."""
    workdir = make_workdir(tmp_path_factory, "tc008_tui")
    spec_file = workdir.parent / "tui-spec.json"
    try:
        require_node_pty(cli_code_dir)
        yield run_tui_session(
            cli_code_dir,
            tc8_home,
            cli_jwt,
            workdir,
            spec_file,
            startup_wait_ms=TUI_STARTUP_WAIT_MS,
            prompt=PROMPT_PONG,
            answer_pattern=TUI_ANSWER_PATTERN,
            answer_timeout_ms=TUI_ANSWER_TIMEOUT_MS,
            quit_keys=TUI_QUIT_KEYS,
            quit_timeout_ms=TUI_QUIT_TIMEOUT_MS,
        )
    finally:
        spec_file.unlink(missing_ok=True)
        shutil.rmtree(workdir.parent, ignore_errors=True)
