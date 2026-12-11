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

"""Drive the CodeMie CLI agents (``codemie-opencode``, ``codemie-pi``, ``codemie``) as subprocesses.

Every run happens in a test-owned CLI home (``HOME`` / ``USERPROFILE`` / ``XDG_*`` point into a
temp folder) with a generated profile, so the user's own ``~/.codemie`` config, credentials and
OpenCode sessions are never read or written. The JWT is passed on the command line (a local,
24 h test token) and is replaced by ``<JWT>`` in everything the helpers keep: the recorded
command, stdout, stderr and any log text read back.
"""

import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterable, Optional

import pytest

from codemie_test_harness.tests.utils.credentials_manager import CredentialsManager
from codemie_test_harness.tests.utils.cli_preview_utils import (
    copy_sso_credential,
    is_preview_stand,
    jwt_token_args,
)

CLI_COMMANDS = {
    "opencode": "codemie-opencode",
    "opencode-acp": "codemie-opencode-acp",
    "pi": "codemie-pi",
    "codemie": "codemie",
}
OPENCODE_BINARY = "opencode"
DEFAULT_CLI_TIMEOUT = 240
REDACTED = "<JWT>"


class Secret(str):
    """A string whose repr never shows its value (keeps tokens out of pytest reports)."""

    def __repr__(self) -> str:
        return REDACTED

    __str__ = str.__str__


def resolve_cli_code_dir() -> Path:
    """The built codemie-code checkout: ``CODEMIE_CODE_DIR``, else a sibling ``codemie-code`` folder."""
    return Path(
        CredentialsManager.get_parameter("CODEMIE_CODE_DIR", "")
        or Path(__file__).resolve().parents[4] / "codemie-code"
    )


# Environment a CLI child (or an npm command) may inherit from the harness process. Everything
# else (harness credentials, ``.env`` secrets, ``CODEMIE_*``) is dropped: a child never needs it.
CHILD_ENV_ALLOWED = frozenset(
    {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "OS",
        "USERNAME",
        "USERDOMAIN",
        "COMPUTERNAME",
        "PROCESSOR_ARCHITECTURE",
        "NUMBER_OF_PROCESSORS",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "PROGRAMDATA",
        "COMMONPROGRAMFILES",
        "COMMONPROGRAMFILES(X86)",
        "COMMONPROGRAMW6432",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TERM",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "ALL_PROXY",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
    }
)
CHILD_ENV_ALLOWED_PREFIXES = ("NPM_", "NODE_")
# An allowed prefix never lets a credential through (``npm_config_//registry/:_authToken`` ...).
# Whole credential-ish words only: ``AUTH`` / ``KEY`` as a separate word (``_auth``, ``SSH_KEY``) but not
# inside another word (``NODE_TLS_REJECT_UNAUTHORIZED`` is a harmless switch and stays).
_CREDENTIAL_NAME = re.compile(
    r"TOKEN|PASSWORD|PASSWD|SECRET|CREDENTIAL|AUTHORIZATION|API_?KEY"
    r"|(?<![A-Z0-9])AUTH(?![A-Z0-9])|(?<![A-Z0-9])KEY(?![A-Z0-9])",
    re.I,
)


def child_environment(passthrough: Iterable[str] = ()) -> dict:
    """The allowlisted part of the harness environment, plus the ``passthrough`` names.

    ``passthrough`` names variables the caller needs as they are (for example ``USERPROFILE`` for
    an npm command that is not given a home of its own).
    """
    extra = {name.upper() for name in passthrough}
    return {
        key: value
        for key, value in os.environ.items()
        if key.upper() in extra
        or (
            not _CREDENTIAL_NAME.search(key)
            and (
                key.upper() in CHILD_ENV_ALLOWED
                or key.upper().startswith(CHILD_ENV_ALLOWED_PREFIXES)
            )
        )
    }


def redact(text: str, secrets: Iterable[str] = ()) -> str:
    """Replace every secret (and any JWT-shaped token) in ``text`` by ``<JWT>``."""
    for secret in secrets:
        if secret:
            text = text.replace(str(secret), REDACTED)
    return re.sub(r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{4,}", REDACTED, text)


@dataclass
class CliResult:
    """Outcome of one subprocess run; all text is already redacted."""

    command: list
    returncode: Optional[int]
    stdout: str
    stderr: str
    timed_out: bool = False
    # Arguments of the OpenCode processes this run started (filled by the spec fixtures).
    engine_launches: list = field(default_factory=list)

    @property
    def engine_run_arguments(self) -> Optional[list]:
        """Arguments of the ``opencode run`` process, or None when no run was started."""
        return next((a for a in self.engine_launches if a and a[0] == "run"), None)

    @property
    def output(self) -> str:
        return f"{self.stdout}\n{self.stderr}"

    def describe(self) -> str:
        """Short, redacted summary for assertion messages."""
        return (
            f"command={' '.join(map(str, self.command))} rc={self.returncode} "
            f"timed_out={self.timed_out}\n--- stdout ---\n{self.stdout[-1500:]}"
            f"\n--- stderr ---\n{self.stderr[-1500:]}"
        )


def resolve_executable(name: str) -> Optional[str]:
    """Absolute path of a CLI on PATH (``.cmd`` shim on Windows), or None."""
    return shutil.which(name)


def kill_process_tree(process: subprocess.Popen) -> None:
    """Kill the process and everything it started (``spawn_process`` made it a group leader)."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
        )
    else:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass  # already gone


def spawn_process(
    args: list, *, env: dict, cwd: Path, stdin: int = subprocess.DEVNULL
) -> subprocess.Popen:
    """Start ``args`` (no shell) with piped, UTF-8 decoded stdout and stderr.

    Git Bash exports PWD/INIT_CWD of the launching shell; OpenCode would take them as its
    project directory instead of ``cwd``. On POSIX the child leads its own process group, so
    ``kill_process_tree`` reaches the engine the CLI launcher starts.
    """
    env = {k: v for k, v in env.items() if k != "INIT_CWD"}
    env["PWD"] = str(cwd)
    return subprocess.Popen(
        [str(a) for a in args],
        stdin=stdin,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        cwd=str(cwd),
        encoding="utf-8",
        errors="replace",
        start_new_session=sys.platform != "win32",
    )


def build_result(
    args: list,
    secrets: list,
    *,
    returncode: Optional[int],
    stdout: Optional[str],
    stderr: Optional[str],
    timed_out: bool,
) -> "CliResult":
    """``CliResult`` with the secrets redacted; no return code when the process timed out."""
    return CliResult(
        command=[redact(str(a), secrets) for a in args],
        returncode=None if timed_out else returncode,
        stdout=redact(stdout or "", secrets),
        stderr=redact(stderr or "", secrets),
        timed_out=timed_out,
    )


def run_process(
    args: list,
    *,
    env: dict,
    cwd: Path,
    timeout: int = DEFAULT_CLI_TIMEOUT,
    secrets: Iterable[str] = (),
) -> CliResult:
    """Run ``args`` (no shell), UTF-8 decoded with errors=replace, with a hard timeout."""
    secrets = [str(s) for s in secrets]
    process = spawn_process(args, env=env, cwd=cwd)
    timed_out = False
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_process_tree(process)
        out, err = process.communicate()
    return build_result(
        args,
        secrets,
        returncode=process.returncode,
        stdout=out,
        stderr=err,
        timed_out=timed_out,
    )


@dataclass
class CliHome:
    """A test-owned home for the CLI agents (config, credentials, logs, OpenCode data)."""

    path: Path
    env: dict = field(default_factory=dict)

    @property
    def codemie_dir(self) -> Path:
        return self.path / ".codemie"

    @property
    def config_file(self) -> Path:
        return self.codemie_dir / "codemie-cli.config.json"

    @property
    def logs_dir(self) -> Path:
        return self.codemie_dir / "logs"


def create_cli_home(root: Path) -> CliHome:
    """Create the isolated home under ``root`` and the environment that points at it."""
    home = root / "cli-home"
    (home / ".codemie").mkdir(parents=True)
    env = child_environment()
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        APPDATA=str(home / "AppData" / "Roaming"),
        LOCALAPPDATA=str(home / "AppData" / "Local"),
        XDG_DATA_HOME=str(home / ".local" / "share"),
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_CACHE_HOME=str(home / ".cache"),
        PYTHONIOENCODING="utf-8",
        NO_COLOR="1",
    )
    return CliHome(path=home, env=env)


def write_profiles(home: CliHome, profiles: dict, active: str) -> None:
    """Write ``codemie-cli.config.json`` with the given profiles into the test-owned home."""
    named = {name: {"name": name, **body} for name, body in profiles.items()}
    home.config_file.write_text(
        json.dumps({"version": 2, "activeProfile": active, "profiles": named}),
        encoding="utf-8",
    )


def mark_workspace_migrated(home: CliHome) -> None:
    """Define an empty ``workspace`` section so the CLI treats the config as already migrated.

    Test-setup choice, not product behaviour: a profile that carries its own ``codeMieProject`` is
    migrated by the CLI's first run (migration 007, ``007-decouple-provider-workspace-config``) into
    the shared ``workspace`` section, which leaves the profile without a project of its own. The next
    INTERACTIVE start then shows the one-time "CodeMie project for profile ..." picker, which swallows
    a typed prompt (reproduced on a clean home with a prior non-interactive run, on the local and the
    preview stand). A real user upgrading with such a profile would meet the same picker, so this is
    reported as a candidate product defect; the marker only keeps the TUI specs about their own subject.
    """
    config = json.loads(home.config_file.read_text(encoding="utf-8"))
    config["workspace"] = {}
    home.config_file.write_text(json.dumps(config), encoding="utf-8")


def gateway_profile(
    gateway_origin: str,
    *,
    default_model: str = "gpt-5-2025-08-07",
) -> dict:
    """Profile body for the CodeMie SSO provider pointing at the local gateway (JWT auth) or,
    with ``CLI_STAND=preview``, at the preview stand (browser SSO credential)."""
    body = {
        "provider": "ai-run-sso",
        "authMethod": "sso" if is_preview_stand() else "jwt",
        "codeMieUrl": gateway_origin,
        "baseUrl": f"{gateway_origin}/code-assistant-api",
        "codeMieProject": "codemie",
        "model": default_model,
    }
    return body


def store_jwt_credential(
    home: CliHome, helper: Path, codemie_code_dir: Path, gateway_origin: str, token: str
) -> CliResult:
    """Store the JWT for the CLI's analytics upload in ``home`` (token only in the child env).

    With ``CLI_STAND=preview`` there is no JWT: the SSO credential of the preview stand is copied
    into ``home`` instead (it is deleted with the home).
    """
    if is_preview_stand():
        error = copy_sso_credential(home.path)
        return CliResult(
            command=["copy-sso-credential"],
            returncode=1 if error else 0,
            stdout="" if error else "copied",
            stderr=error or "",
        )
    env = dict(home.env, LOCAL_TEST_JWT=str(token))
    return run_process(
        ["node", helper, codemie_code_dir, gateway_origin],
        env=env,
        cwd=home.path,
        timeout=60,
        secrets=[token],
    )


def cli_agent_command(
    agent: str,
    *,
    profile: str,
    token: str,
    model: Optional[str] = None,
    task: Optional[str] = None,
    reasoning_effort: Optional[str] = None,
    extra_args: Iterable[str] = (),
) -> list:
    """The command line ``codemie-<agent> --profile ... [--jwt-token ...] [--model ...] ...``."""
    executable = resolve_executable(CLI_COMMANDS[agent])
    if executable is None:
        raise FileNotFoundError(f"{CLI_COMMANDS[agent]} is not on PATH")
    args = [executable, "--profile", profile, *jwt_token_args(token)]
    if model:
        args += ["--model", model]
    if reasoning_effort:
        args += ["--reasoning-effort", reasoning_effort]
    args += list(extra_args)
    if task:
        args += ["--task", task]
    return args


def run_cli_agent(
    home: CliHome,
    agent: str,
    *,
    profile: str,
    token: str,
    cwd: Path,
    model: Optional[str] = None,
    task: Optional[str] = None,
    reasoning_effort: Optional[str] = None,
    extra_args: Iterable[str] = (),
    timeout: int = DEFAULT_CLI_TIMEOUT,
) -> CliResult:
    """Run ``codemie-<agent> --profile ... [--jwt-token ...]`` in the isolated home."""
    args = cli_agent_command(
        agent,
        profile=profile,
        token=token,
        model=model,
        task=task,
        reasoning_effort=reasoning_effort,
        extra_args=extra_args,
    )
    return run_process(args, env=home.env, cwd=cwd, timeout=timeout, secrets=[token])


class StartedProcess:
    """A process that runs in the background while the spec looks at it from outside.

    Same environment rules as ``run_process`` (no stdin, ``PWD`` set to ``cwd``); a worker thread
    drains stdout and stderr so a long answer cannot block the child on a full pipe.
    """

    def __init__(
        self, args: list, *, env: dict, cwd: Path, secrets: Iterable[str] = ()
    ):
        self.secrets = [str(s) for s in secrets]
        self.args = [str(a) for a in args]
        self.process = spawn_process(self.args, env=env, cwd=cwd)
        self._output: dict = {}
        self._worker = threading.Thread(target=self._drain, daemon=True)
        self._worker.start()

    def _drain(self) -> None:
        out, err = self.process.communicate()
        self._output.update(out=out or "", err=err or "")

    @property
    def pid(self) -> int:
        return self.process.pid

    def is_running(self) -> bool:
        return self.process.poll() is None

    def finish(self, timeout: float) -> CliResult:
        """Wait for the process (killing its tree after ``timeout``) and return the redacted result."""
        self._worker.join(timeout)
        timed_out = self._worker.is_alive()
        if timed_out:
            kill_process_tree(self.process)
            self._worker.join(30)
        return build_result(
            self.args,
            self.secrets,
            returncode=self.process.returncode,
            stdout=self._output.get("out", ""),
            stderr=self._output.get("err", ""),
            timed_out=timed_out,
        )


def start_cli_agent(
    home: CliHome,
    agent: str,
    *,
    profile: str,
    token: str,
    cwd: Path,
    model: Optional[str] = None,
    task: Optional[str] = None,
) -> StartedProcess:
    """Start ``codemie-<agent> ...`` without waiting for it (see ``StartedProcess``)."""
    args = cli_agent_command(
        agent, profile=profile, token=token, model=model, task=task
    )
    return StartedProcess(args, env=home.env, cwd=cwd, secrets=[token])


# --- readers: OpenCode config, process arguments, session data -------------------------------

_JSON_START = re.compile(r"^\{\s*$", re.MULTILINE)


def parse_printed_config(stdout: str) -> dict:
    """The JSON object ``--print-config`` prints after any warning lines."""
    match = _JSON_START.search(stdout)
    if match is None:
        raise ValueError(f"no JSON config in output: {stdout[:300]!r}")
    return json.JSONDecoder().raw_decode(stdout[match.start() :])[0]


def provider_model_ids(config: dict, provider_id: str) -> list:
    """Model ids listed under ``provider.<provider_id>.models`` of an OpenCode config."""
    return list(config.get("provider", {}).get(provider_id, {}).get("models", {}))


_CLI_STARTING = re.compile(r'message="cli starting".*? args="(?P<args>.*?)" role=')


def opencode_process_arguments(home: CliHome) -> list:
    """Argument lists of every ``opencode`` process the CLI started in ``home``.

    OpenCode logs ``cli starting ... args=[...]`` for each process it launches into
    ``<XDG_DATA_HOME>/opencode/log/opencode.log``; a one-shot ``--task`` run has already
    exited when it returns, so the log is the only place to read the real arguments.
    """
    log = home.path / ".local" / "share" / "opencode" / "log" / "opencode.log"
    if not log.exists():
        return []
    launches = []
    for line in redact(log.read_text(encoding="utf-8", errors="replace")).splitlines():
        match = _CLI_STARTING.search(line)
        if match:
            launches.append(json.loads(json.loads(f'"{match.group("args")}"')))
    return launches


def opencode_sessions(home: CliHome) -> list:
    """Top-level OpenCode sessions stored in ``home`` as ``{id, title, directory, model}`` dicts.

    Read straight from OpenCode's SQLite store (read-only). ``opencode session list`` is not used
    because it starts OpenCode's managed background service on a fixed port, which collides with
    the user's own OpenCode service. The table name is that of OpenCode 2.x (``session_v2``).
    """
    db = home.path / ".local" / "share" / "opencode" / "opencode.db"
    if not db.exists():
        return []
    connection = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT id, title, directory, model FROM session_v2 "
            "WHERE parent_id IS NULL ORDER BY time_created"
        ).fetchall()
    finally:
        connection.close()
    return [
        {
            "id": r[0],
            "title": r[1],
            "directory": r[2],
            "model": json.loads(r[3]) if r[3] else None,
        }
        for r in rows
    ]


def opencode_bundled_model_ids(home: CliHome, cwd: Path, timeout: int = 60) -> list:
    """``provider/model`` ids of OpenCode's own bundled catalog (``opencode models``).

    ``--standalone`` keeps it off the managed background service (a fixed port that may belong
    to the user's own OpenCode).
    """
    result = run_process(
        [resolve_executable(OPENCODE_BINARY), "models", "--standalone"],
        env=home.env,
        cwd=cwd,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(f"opencode models failed: {result.describe()}")
    return [line.strip() for line in result.stdout.splitlines() if "/" in line]


def argument_after(arguments: list, flag: str) -> Optional[str]:
    """The value that follows ``flag`` in an argument list, or None."""
    return arguments[arguments.index(flag) + 1] if flag in arguments[:-1] else None


# --- codemie-pi: package install, MCP summary and models.json -------------------------------


def run_pi_probe(
    home: CliHome,
    helper: Path,
    code_dir: Path,
    action: str,
    project: Path,
    *,
    catalog: Optional[Path] = None,
    timeout: int = 300,
) -> CliResult:
    """Run one ``cli_pi_probe.mjs`` action (``packages`` / ``mcp`` / ``models``) in ``home``."""
    args = ["node", helper, code_dir, action, project]
    if catalog is not None:
        args.append(catalog)
    return run_process(args, env=home.env, cwd=project, timeout=timeout)


def pi_list(
    home: CliHome, project: Path, agent_dir: Path, timeout: int = 60
) -> CliResult:
    """``pi list`` with ``PI_CODING_AGENT_DIR`` pointing at ``agent_dir``."""
    executable = resolve_executable("pi")
    if executable is None:
        pytest.fail(
            "blocked: `pi` is not on PATH (the Pi coding agent must be installed to list packages)",
            pytrace=False,
        )
    env = dict(home.env, PI_CODING_AGENT_DIR=str(agent_dir))
    return run_process([executable, "list"], env=env, cwd=project, timeout=timeout)


def pi_managed_agent_dir(project: Path) -> Path:
    """The agent dir ``codemie-pi`` redirects Pi to: ``<project>/.pi/codemie/agent``."""
    return project / ".pi" / "codemie" / "agent"


def last_json_line(stdout: str) -> dict:
    """The JSON object on the last non-empty line of ``stdout``."""
    lines = [line for line in stdout.splitlines() if line.strip()]
    return json.loads(lines[-1])


def read_text_files(folder: Path, pattern: str, secrets: Iterable[str] = ()) -> str:
    """Redacted, concatenated text of every file matching ``pattern`` under ``folder``.

    ``secrets`` are redacted verbatim on top of any JWT-shaped token (see ``redact``).
    """
    return redact(
        "\n".join(
            path.read_text(encoding="utf-8", errors="replace")
            for path in sorted(folder.glob(pattern))
            if path.is_file()
        ),
        secrets,
    )


def snapshot_tree(root: Path) -> Optional[list]:
    """Sorted ``(relative path, mtime_ns)`` pairs under ``root``, or None when it does not exist."""
    if not root.exists():
        return None
    return sorted(
        (str(path.relative_to(root)), path.stat().st_mtime_ns)
        for path in root.rglob("*")
    )


# --- CodeMie session records, hook log and a v1-upgraded OpenCode database (session-sync helpers) ---------------

HOOK_ROUTED = re.compile(r'\[hook:router\] Routing event: original="(?P<name>\w+)"')
_METRIC_SENT = re.compile(r"Successfully sent metric: Metric '(?P<name>\w+)'")
TOOL_HOOK_EVENTS = ("PreToolUse", "PostToolUse")
SESSION_END_SENT_LINE = "[hook:SessionEnd] Session end metrics sent successfully"
SESSION_END_FAILED_LINE = "[hook:SessionEnd] Failed to send metrics"
V1_STALE_SESSION_ID = "ses_v1_stale"
V1_TABLES = ("session", "message", "part")

# OpenCode v1 tables that an upgraded database keeps next to the v2 ones (``session_v2`` ...).
_V1_TABLES_SQL = """
CREATE TABLE session (id text PRIMARY KEY, project_id text NOT NULL, parent_id text,
  slug text NOT NULL, directory text NOT NULL, title text NOT NULL, version text NOT NULL,
  time_created integer NOT NULL, time_updated integer NOT NULL);
CREATE TABLE message (id text PRIMARY KEY, session_id text NOT NULL,
  time_created integer NOT NULL, time_updated integer NOT NULL, data text NOT NULL);
CREATE TABLE part (id text PRIMARY KEY, message_id text NOT NULL, session_id text NOT NULL,
  time_created integer NOT NULL, time_updated integer NOT NULL, data text NOT NULL);
"""


def with_debug_logging(home: CliHome) -> CliHome:
    """A copy of ``home`` whose runs write the CLI debug log (``CODEMIE_DEBUG=1``)."""
    return replace(home, env={**home.env, "CODEMIE_DEBUG": "1"})


def same_folder(first: str, second: Path) -> bool:
    """Whether ``first`` and ``second`` are the same folder (false when either does not exist)."""
    try:
        return os.path.samefile(first, second)
    except OSError:
        return False


def codemie_session_ids(home: CliHome, workdir: Path) -> list:
    """Ids of the CodeMie sessions started in ``workdir`` (live or ``completed_`` record)."""
    found = {}
    for record_path in (home.codemie_dir / "sessions").glob("*.json"):
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        directory = record.get("workingDirectory")
        if directory and same_folder(directory, workdir):
            found[record["sessionId"]] = record.get("startTime", 0)
    return sorted(found, key=found.get)


def session_files(home: CliHome, session_id: str) -> dict:
    """``record`` / ``conversation`` / ``metrics`` files of a CodeMie session (live or ``completed_``)."""
    folder = home.codemie_dir / "sessions"
    files = {}
    for kind, suffix in (
        ("record", ".json"),
        ("conversation", "_conversation.jsonl"),
        ("metrics", "_metrics.jsonl"),
    ):
        for prefix in ("", "completed_"):
            candidate = folder / f"{prefix}{session_id}{suffix}"
            if candidate.exists():
                files[kind] = candidate
                break
    return files


def read_session_record(home: CliHome, session_id: str) -> Optional[dict]:
    """The session record JSON of a CodeMie session, or None when it has no record file."""
    path = session_files(home, session_id).get("record")
    return json.loads(path.read_text(encoding="utf-8")) if path else None


def read_json_lines(path: Optional[Path]) -> list:
    """Parsed lines of a JSONL file; empty for a missing path or file."""
    if path is None or not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def session_log_lines(home: CliHome, session_id: str) -> list:
    """Debug-log lines (``<home>/.codemie/logs``) of one CodeMie session, in log order (redacted)."""
    text = read_text_files(home.logs_dir, "debug-*.log")
    marker = f"[{session_id}]"
    return [line for line in text.splitlines() if marker in line]


def routed_hook_events(log_lines: list) -> list:
    """Names of the hook events ``codemie hook`` routed, e.g. ``UserPromptSubmit``, ``Stop``."""
    return [m.group("name") for m in map(HOOK_ROUTED.search, log_lines) if m]


def stamped_hook_events(log_lines: list) -> list:
    """``(timestamp, event name)`` of every routed hook event, in log order."""
    return [
        (line[1:25], match.group("name"))
        for line in log_lines
        if (match := HOOK_ROUTED.search(line))
    ]


def sent_metric_names(log_lines: list) -> list:
    """Names of the metrics the CLI logged as successfully sent."""
    return [m.group("name") for m in map(_METRIC_SENT.search, log_lines) if m]


def end_metric_log_counts(log_lines: list) -> tuple:
    """``(sent, failed)``: how many lines announce the SessionEnd metric as sent / as failed."""
    sent = sum(SESSION_END_SENT_LINE in line for line in log_lines)
    failed = sum(SESSION_END_FAILED_LINE in line for line in log_lines)
    return sent, failed


def session_folder_listing(home: CliHome) -> list:
    """Sorted file names under ``<home>/.codemie/sessions`` (empty when the folder is absent)."""
    folder = home.codemie_dir / "sessions"
    return sorted(path.name for path in folder.glob("*")) if folder.exists() else []


def debug_log_lines_mentioning(home: CliHome, needle: str) -> list:
    """Lines of every debug log under ``<home>/.codemie/logs`` that contain ``needle`` (redacted)."""
    text = read_text_files(home.logs_dir, "debug-*.log")
    return [line for line in text.splitlines() if needle in line]


def build_v1_upgraded_opencode_db(
    home: CliHome, cwd: Path, stale_prompt: str, timeout: int = 90
) -> Path:
    """Make ``home``'s ``opencode.db`` look like a database upgraded from OpenCode v1.

    OpenCode creates and migrates its own v2 database on start (a run with an unknown model
    stops right after that); the v1 tables ``session`` / ``message`` / ``part`` are then added
    with one stale session, the way an upgrade leaves them. Any v2 session rows that start
    created are removed, so the only sessions in the file are the stale v1 one and the ones a
    later run creates.
    """
    db = home.path / ".local" / "share" / "opencode" / "opencode.db"
    run_process(
        [
            resolve_executable(OPENCODE_BINARY),
            "run",
            "init",
            "--standalone",
            "--model",
            "no-such-provider/no-such-model",
        ],
        env=home.env,
        cwd=cwd,
        timeout=timeout,
    )
    if not db.exists():
        raise RuntimeError("OpenCode did not create its database")
    connection = sqlite3.connect(str(db))
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if "session_v2" not in tables:
            raise RuntimeError("OpenCode did not create its v2 tables")
        for v2_table in (
            "session_part",
            "session_message",
            "session_inbox",
            "session_v2",
        ):
            connection.execute(f"DELETE FROM {v2_table}")
        connection.executescript(_V1_TABLES_SQL)
        stamp = 1_700_000_000_000
        connection.execute(
            "INSERT INTO session VALUES (?, 'global', NULL, 'stale', ?, ?, '1.19.6', ?, ?)",
            (V1_STALE_SESSION_ID, str(cwd), "Stale v1 session", stamp, stamp),
        )
        connection.execute(
            "INSERT INTO message VALUES ('msg_v1_stale', ?, ?, ?, ?)",
            (
                V1_STALE_SESSION_ID,
                stamp,
                stamp,
                json.dumps({"role": "user", "time": {"created": stamp}}),
            ),
        )
        connection.execute(
            "INSERT INTO part VALUES ('prt_v1_stale', 'msg_v1_stale', ?, ?, ?, ?)",
            (
                V1_STALE_SESSION_ID,
                stamp,
                stamp,
                json.dumps({"type": "text", "text": stale_prompt}),
            ),
        )
        connection.commit()
    finally:
        connection.close()
    return db
