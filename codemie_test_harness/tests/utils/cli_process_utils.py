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

"""Look at the operating system's process and listening-port listing from outside.

Used by the CLI specs that must show two ``codemie-opencode`` sessions alive at the same moment
(``OpenCode run --standalone`` opens its own server socket) and that nothing of them is left
afterwards. Windows (primary) reads ``Get-CimInstance Win32_Process`` and ``Get-NetTCPConnection``
in one PowerShell call; other systems read ``ps`` and ``ss`` (``lsof`` when ``ss`` is missing).
Only processes of the trees started by the spec are ever reported or touched.
"""

import json
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

from codemie_test_harness.tests.utils.cli_agent_utils import (
    StartedProcess,
    child_environment,
    redact,
)

LISTING_TIMEOUT_SECONDS = 30
OBSERVE_INTERVAL_SECONDS = 0.1
OPENCODE_PROCESS_NAME = "opencode"

# Processes come from one CIM query; the listening ports from ``netstat -ano`` (about 0.04 s, where
# ``Get-NetTCPConnection`` alone takes about 1 s), so one listing is fast enough to catch a
# short-lived engine process.
_WINDOWS_LISTING = (
    "Get-CimInstance Win32_Process | "
    "Select-Object ProcessId,ParentProcessId,Name,CommandLine | "
    "ConvertTo-Json -Compress -Depth 3"
)
_NETSTAT_LISTENING = re.compile(r"^\s*TCP\s+\S+:(\d+)\s+\S+\s+LISTENING\s+(\d+)\s*$")


@dataclass(frozen=True)
class OsProcess:
    pid: int
    ppid: int
    name: str
    args: str


@dataclass
class OsListing:
    """One snapshot: every process, and the listening TCP ports as ``{pid: {ports}}``."""

    processes: list
    listening: dict

    def descendants(self, root_pid: int) -> list:
        """The process ``root_pid`` and every process below it, in listing order."""
        children = {}
        for process in self.processes:
            children.setdefault(process.ppid, []).append(process)
        found, queue = {root_pid}, [root_pid]
        while queue:
            for child in children.get(queue.pop(), []):
                if child.pid not in found:
                    found.add(child.pid)
                    queue.append(child.pid)
        return [p for p in self.processes if p.pid in found]

    def ports_of(self, pids: Iterable[int]) -> set:
        return {port for pid in pids for port in self.listening.get(pid, set())}

    def listeners_on(self, ports: Iterable[int]) -> dict:
        """``{port: [pid, ...]}`` of the processes that still listen on any of ``ports``."""
        wanted = set(ports)
        return {
            port: sorted(pid for pid, owned in self.listening.items() if port in owned)
            for port in wanted
            if any(port in owned for owned in self.listening.values())
        }


def is_opencode_engine(process: OsProcess) -> bool:
    """Whether the process is the OpenCode engine itself (name ``opencode`` / ``opencode.exe``)."""
    return process.name.lower().removesuffix(".exe") == OPENCODE_PROCESS_NAME


def argument_value(args: str, flag: str) -> Optional[str]:
    """The value after ``flag`` in a command-line string, quotes removed, or None."""
    match = re.search(rf'(?:^|\s){re.escape(flag)}\s+(?:"([^"]*)"|(\S+))', args)
    return (match.group(1) or match.group(2)) if match else None


def has_flag(args: str, flag: str) -> bool:
    return re.search(rf"(?:^|\s){re.escape(flag)}(?:\s|$)", args) is not None


def _run_listing(command: list) -> str:
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=LISTING_TIMEOUT_SECONDS,
        env=child_environment(),
        check=False,
    )
    return completed.stdout


def _windows_listing() -> OsListing:
    raw = _run_listing(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            _WINDOWS_LISTING,
        ]
    )
    items = json.loads(raw[raw.index("[") :]) if "[" in raw else []
    processes = [
        OsProcess(
            pid=int(item["ProcessId"]),
            ppid=int(item["ParentProcessId"] or 0),
            name=item["Name"] or "",
            args=redact(item["CommandLine"] or ""),
        )
        for item in items
    ]
    listening: dict = {}
    for line in _run_listing(["netstat", "-ano"]).splitlines():
        match = _NETSTAT_LISTENING.match(line)
        if match:
            listening.setdefault(int(match.group(2)), set()).add(int(match.group(1)))
    return OsListing(processes, listening)


def _posix_listening() -> dict:
    listening: dict = {}
    if shutil.which("ss"):
        for line in _run_listing(["ss", "-ltnpH"]).splitlines():
            parts = line.split()
            if len(parts) < 4:
                continue
            port = int(parts[3].rsplit(":", 1)[-1])
            for pid in re.findall(r"pid=(\d+)", line):
                listening.setdefault(int(pid), set()).add(port)
    elif shutil.which("lsof"):
        for line in _run_listing(
            ["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpn"]
        ).splitlines():
            if line.startswith("p"):
                current = int(line[1:])
            elif line.startswith("n") and ":" in line:
                listening.setdefault(current, set()).add(int(line.rsplit(":", 1)[-1]))
    return listening


def _posix_listing() -> OsListing:
    processes = []
    for line in _run_listing(["ps", "-eo", "pid=,ppid=,comm=,args="]).splitlines():
        parts = line.split(None, 3)
        if len(parts) >= 3:
            processes.append(
                OsProcess(
                    pid=int(parts[0]),
                    ppid=int(parts[1]),
                    name=parts[2].rsplit("/", 1)[-1],
                    args=redact(parts[3] if len(parts) > 3 else ""),
                )
            )
    return OsListing(processes, _posix_listening())


def os_listing() -> OsListing:
    """One snapshot of the OS process table and the listening TCP ports."""
    return _windows_listing() if sys.platform == "win32" else _posix_listing()


@dataclass
class OverlapObservation:
    """What the observer saw of one started ``codemie-opencode`` session while others ran.

    ``engine_args`` / ``engine_pids`` come from the last listing in which BOTH sessions were alive
    in the same listing (the overlap); ``ports`` accumulates the listening ports of the session's
    OpenCode processes over every such listing.
    """

    engine_args: str = ""
    engine_pids: set = field(default_factory=set)
    ports: set = field(default_factory=set)


@dataclass
class Overlap:
    """Result of observing two sessions: whether they overlapped, and what each looked like."""

    achieved: bool
    first: OverlapObservation
    second: OverlapObservation
    seen_pids: set
    listings: int


def observe_overlap(
    first: StartedProcess,
    second: StartedProcess,
    *,
    engine_matches: tuple,
    timeout: float,
    ports_wait: float = 20.0,
    listing: Callable[[], OsListing] = os_listing,
) -> Overlap:
    """Poll the OS listing while the two sessions run and record their ``opencode run`` engines.

    ``engine_matches`` are the two ``--model`` values (``provider/model``) of the sessions; an
    engine whose command line shows a different ``--model`` is not the session's. Overlap means
    one listing holds an ``opencode run`` process of each tree.
    After the overlap is seen the observer keeps polling (up to ``ports_wait`` seconds, while both
    still run) until each engine shows a listening port, so a socket opened a moment after the
    process started is still seen inside the overlap.
    """
    observations = (OverlapObservation(), OverlapObservation())
    roots = (first, second)
    seen_pids: set = set()
    listings = 0
    overlap_at: Optional[float] = None
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and (first.is_running() or second.is_running()):
        snapshot = listing()
        listings += 1
        engines = []
        tree_pids: list = []
        for root, model in zip(roots, engine_matches):
            tree = snapshot.descendants(root.pid)
            engine_tree = [p for p in tree if is_opencode_engine(p)]
            seen_pids.update(p.pid for p in engine_tree)
            tree_pids.append({p.pid for p in engine_tree})
            engines.append(
                [
                    p
                    for p in tree
                    if is_opencode_engine(p)
                    and has_flag(p.args, "run")
                    # Some OpenCode builds start `opencode run` without `--model` in the process
                    # command line (the model reaches it another way): the tree then identifies
                    # the session; a `--model` that IS shown must be the session's own.
                    and argument_value(p.args, "--model") in (None, model)
                ]
            )
        if all(engines):
            if overlap_at is None:
                overlap_at = time.monotonic()
            for observation, found, pids in zip(observations, engines, tree_pids):
                observation.engine_args = found[0].args
                observation.engine_pids = {p.pid for p in found}
                # The socket is opened by the engine's `serve` child, not by `run` itself.
                observation.ports |= snapshot.ports_of(pids)
            if all(o.ports for o in observations) or (
                time.monotonic() - overlap_at > ports_wait
            ):
                break
        time.sleep(OBSERVE_INTERVAL_SECONDS)
    return Overlap(
        achieved=overlap_at is not None,
        first=observations[0],
        second=observations[1],
        seen_pids=seen_pids,
        listings=listings,
    )


def leftovers(
    seen_pids: Iterable[int], ports: Iterable[int], listing: OsListing
) -> dict:
    """Processes of the case still alive and ports still listening after the sessions exited.

    A process counts as the case's when its pid was seen as an OpenCode engine of a started tree,
    or when it is an OpenCode engine whose parent is one of those pids.
    """
    seen = set(seen_pids)
    alive = [
        p
        for p in listing.processes
        if is_opencode_engine(p) and (p.pid in seen or p.ppid in seen)
    ]
    return {
        "processes": [f"{p.pid}: {p.args[:200]}" for p in alive],
        "ports": listing.listeners_on(ports),
    }


def is_opencode_process(process: OsProcess) -> bool:
    """An OpenCode engine by process name, or by the executable named in its command line."""
    if is_opencode_engine(process):
        return True
    match = re.match(r'\s*(?:"([^"]+)"|(\S+))', process.args)
    executable = (match.group(1) or match.group(2)) if match else ""
    base = re.split(r"[\\/]", executable)[-1].lower()
    return base.removesuffix(".exe").removesuffix(".cmd") == OPENCODE_PROCESS_NAME


class SpawnWatch:
    """Shows whether a launched process started any ``opencode`` process.

    Taken before the launch it records the OpenCode processes that already exist (other sessions);
    ``sample`` then looks at the tree rooted at the launched pid (a ``.CMD`` wrapper starts node
    children, so the tree is walked, not just the direct children) and at every OpenCode process
    that did not exist before. ``started()`` is the union, as ``{pid: command line}``; it is empty
    only when nothing of OpenCode was started during the watched window.

    The check is best-effort: it can only see what an OS listing shows, so a child that starts and
    ends between two listings is missed. ``alive_samples`` counts the listings that still showed the
    launched process, so a test can tell "watched while the launcher ran" from "launcher gone before
    the first listing".
    """

    def __init__(self, listing: Callable[[], OsListing] = os_listing):
        self._listing = listing
        self.before = {p.pid for p in listing().processes if is_opencode_process(p)}
        self.samples = 0
        self.alive_samples = 0
        self._started: dict = {}

    def sample(self, root_pid: int) -> None:
        snapshot = self._listing()
        self.samples += 1
        if any(p.pid == root_pid for p in snapshot.processes):
            self.alive_samples += 1
        tree = {p.pid for p in snapshot.descendants(root_pid)}
        for process in snapshot.processes:
            if not is_opencode_process(process) or process.pid == root_pid:
                continue
            if process.pid in tree or process.pid not in self.before:
                self._started[process.pid] = process.args[:200]

    def watch(self, root_pid: int, is_running: Callable[[], bool], timeout: float):
        """Sample until the launched process ends (or ``timeout``), then once more after it."""
        deadline = time.monotonic() + timeout
        while is_running() and time.monotonic() < deadline:
            self.sample(root_pid)
            time.sleep(OBSERVE_INTERVAL_SECONDS)
        self.sample(root_pid)

    def started(self) -> dict:
        return dict(self._started)
