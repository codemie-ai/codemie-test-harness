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

"""JSON-RPC over stdio client for ``codemie-opencode-acp`` (Agent Client Protocol).

The agent speaks one JSON-RPC message per line on stdout and reads one per line on stdin.
``AcpProcess`` starts it with an allowlisted environment (see ``cli_agent_utils``), reads
stdout and stderr on background threads and keeps every raw stdout line, so a spec can also
check that nothing but JSON-RPC reached stdout. All text kept is redacted.
"""

import json
import queue
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

from hamcrest import assert_that, has_key, is_, not_

from codemie_test_harness.tests.utils.cli_process_utils import SpawnWatch
from codemie_test_harness.tests.utils.cli_agent_utils import (
    CliResult,
    kill_process_tree,
    redact,
    spawn_process,
)

ACP_REQUEST_TIMEOUT_SECONDS = 20
# The first request of a process (`initialize`) also pays the cold start of the launcher (Node
# start-up, the CLI loading its configuration and the engine); one cold start took longer than
# ACP_REQUEST_TIMEOUT_SECONDS. Only that first request gets this window; every later request
# keeps its own timeout, and a silent agent still fails with the process output.
ACP_INITIALIZE_TIMEOUT_SECONDS = 60
ACP_PROMPT_TIMEOUT_SECONDS = 120
ACP_EXIT_TIMEOUT_SECONDS = 15
JSONRPC = "2.0"


def rpc_request(request_id: int, method: str, params: dict) -> dict:
    return {"jsonrpc": JSONRPC, "id": request_id, "method": method, "params": params}


def parse_json_line(line: str) -> Optional[dict]:
    """The JSON-RPC object on ``line``, or None when the line is not a JSON object."""
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def is_json_rpc(line: str) -> bool:
    message = parse_json_line(line)
    return message is not None and message.get("jsonrpc") == JSONRPC


class AcpProcess:
    """A running ACP agent process with line-based JSON-RPC I/O."""

    def __init__(
        self,
        args: list,
        *,
        env: dict,
        cwd: Path,
        secrets: Iterable[str] = (),
    ):
        self.args = [str(a) for a in args]
        self.secrets = [str(s) for s in secrets]
        self.process = spawn_process(self.args, env=env, cwd=cwd, stdin=subprocess.PIPE)
        self.stdout_lines: list = []  # lines handed out by read_message
        self.transcript: list = []  # every line the process wrote to stdout
        self.stderr_lines: list = []
        self._lines: queue.Queue = queue.Queue()
        self._buffer: list = []
        self._threads = [
            threading.Thread(target=self._pump_stdout, daemon=True),
            threading.Thread(target=self._pump_stderr, daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def _pump_stdout(self) -> None:
        for line in self.process.stdout:
            text = redact(line.rstrip("\r\n"), self.secrets)
            self.transcript.append(text)
            self._lines.put(text)
        self._lines.put(None)

    def _pump_stderr(self) -> None:
        for line in self.process.stderr:
            self.stderr_lines.append(redact(line.rstrip("\r\n"), self.secrets))

    @property
    def stderr(self) -> str:
        return "\n".join(self.stderr_lines)

    @property
    def stdout(self) -> str:
        return "\n".join(self.transcript)

    def send(self, message: dict) -> None:
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def send_if_running(self, message: dict) -> None:
        """``send``, but a process that already ended (no stdin left to write to) is not an error."""
        try:
            self.send(message)
        except OSError:
            pass

    def read_message(self, timeout: float) -> Optional[dict]:
        """Next non-empty stdout line parsed as a JSON object; None on timeout or end of output.

        A line that is not a JSON object comes back as ``{"_plain_text": <line>}`` and stays in
        ``stdout_lines`` for the stdout-purity checks.
        """
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty:
                return None
            if line is None:
                self._lines.put(None)
                return None
            if not line.strip():
                continue
            self.stdout_lines.append(line)
            return parse_json_line(line) or {"_plain_text": line}

    def read_until(self, predicate: Callable[[dict], bool], timeout: float) -> tuple:
        """Read messages until ``predicate`` holds: ``(matching message or None, all read)``."""
        deadline = time.monotonic() + timeout
        seen = []
        while True:
            message = self.read_message(max(deadline - time.monotonic(), 0))
            if message is None:
                return None, seen
            seen.append(message)
            if predicate(message):
                return message, seen

    def request(self, message: dict, timeout: float = ACP_REQUEST_TIMEOUT_SECONDS):
        """Send ``message`` and read until the response with its id: ``(response, notifications)``."""
        self.send(message)
        response, seen = self.read_until(
            lambda m: m.get("id") == message["id"] and "method" not in m, timeout
        )
        return response, [m for m in seen if m is not response]

    def close_stdin(self) -> None:
        self.process.stdin.close()

    def wait(self, timeout: float) -> Optional[int]:
        """Exit code, or None when the process is still running after ``timeout``."""
        try:
            code = self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        for thread in self._threads:  # let the readers reach the end of the output
            thread.join(timeout=5)
        return code

    def is_running(self) -> bool:
        return self.process.poll() is None

    def stop(self) -> None:
        """Kill the process tree this object started (only used for clean-up)."""
        if self.process.poll() is None:
            kill_process_tree(self.process)
        for thread in self._threads:  # they end at EOF once the process is gone
            thread.join(timeout=5)
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            try:
                stream.close()
            except (OSError, ValueError):
                pass

    def describe(self) -> str:
        return (
            f"command={' '.join(redact(a, self.secrets) for a in self.args)} "
            f"rc={self.process.poll()}\n--- stdout ---\n"
            f"{self.stdout[-1500:]}\n--- stderr ---\n{self.stderr[-1500:]}"
        )


def model_options(session_new_result: dict) -> list:
    """Values of the ``model`` select of a ``session/new`` result (``configOptions``).

    Handles the flat ``options: [{value, name}]`` and the grouped ``options: [{group, options}]``
    form; returns the option values in order.
    """
    values = []
    for option in session_new_result.get("configOptions") or []:
        if option.get("id") != "model":
            continue
        for item in option.get("options") or []:
            if "options" in item:
                values.extend(sub.get("value") for sub in item["options"])
            else:
                values.append(item.get("value"))
    return [value for value in values if value]


def current_model_values(
    session_new_result: dict, notifications: Iterable[dict]
) -> dict:
    """Every place the agent reports the session's current model, by source name."""
    found = {}
    for option in session_new_result.get("configOptions") or []:
        if option.get("id") == "model" and option.get("currentValue"):
            found["session/new configOptions[model].currentValue"] = option[
                "currentValue"
            ]
    models = session_new_result.get("models") or {}
    if models.get("currentModelId"):
        found["session/new models.currentModelId"] = models["currentModelId"]
    for note in notifications:
        update = (note.get("params") or {}).get("update") or {}
        for option in update.get("configOptions") or []:
            if option.get("id") == "model" and option.get("currentValue"):
                found["session/update configOptions[model].currentValue"] = option[
                    "currentValue"
                ]
        if update.get("currentModelId"):
            found["session/update currentModelId"] = update["currentModelId"]
    return found


def agent_message_text(notifications: Iterable[dict], session_id: str) -> str:
    """Concatenated text of the ``agent_message_chunk`` updates of ``session_id``, in order."""
    parts = []
    for note in notifications:
        params = note.get("params") or {}
        update = params.get("update") or {}
        if (
            note.get("method") == "session/update"
            and params.get("sessionId") == session_id
            and update.get("sessionUpdate") == "agent_message_chunk"
        ):
            parts.append((update.get("content") or {}).get("text") or "")
    return "".join(parts)


@dataclass
class AcpSession:
    """Everything one ACP conversation produced; ``None`` where the agent never answered."""

    process: AcpProcess
    model: str
    project: Path
    initialize: Optional[dict] = None
    stdout_after_initialize: list = field(default_factory=list)
    new_session: Optional[dict] = None
    new_session_notifications: list = field(default_factory=list)
    prompt: Optional[dict] = None
    prompt_notifications: list = field(default_factory=list)
    unknown_method: Optional[dict] = None
    still_running_after_unknown_method: bool = False
    exit_code: Optional[int] = None

    @property
    def session_id(self) -> Optional[str]:
        return ((self.new_session or {}).get("result") or {}).get("sessionId")


def acp_result(response: Optional[dict], what: str, session: AcpSession) -> dict:
    """The ``result`` object of a response; fails with the process output when there is none."""
    assert_that(
        response is not None,
        is_(True),
        f"no response to {what} within the timeout\n{session.process.describe()}",
    )
    assert_that(response, not_(has_key("error")), f"{what}: {response}")
    assert_that(response, has_key("result"), f"{what}: {response}")
    return response["result"]


@dataclass
class AcpPrintConfigRun:
    """``codemie-opencode-acp --print-config`` run to its end, with the OS listings taken meanwhile."""

    result: CliResult
    watch: SpawnWatch


@dataclass
class AcpUnconfiguredRun:
    """The agent started in an empty home (no credential, no profile) and given ``initialize``."""

    process: AcpProcess
    watch: SpawnWatch
    exit_code: Optional[int]

    @property
    def output(self) -> str:
        return f"{self.process.stdout}\n{self.process.stderr}"
