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

"""Helpers for the workflow recovery checks.

Most reads of an execution are a raw GET: a released SDK may not carry the `recovery`
object. `get_via_sdk` reads through the SDK model for the checks that need the SDK to
carry it. The stub that plays the MCP service is read over plain HTTP.
"""

import time
import uuid
from typing import Callable, Optional

import requests
from codemie_sdk.models.workflow import (
    WorkflowCreateRequest,
    WorkflowExecution,
    WorkflowMode,
)

from codemie_test_harness.tests import API_DOMAIN, PROJECT, VERIFY_SSL
from codemie_test_harness.tests.test_data.workflow_recovery_test_data import (
    stub_workflow_yaml,
)
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.http_utils import RequestHandler

RECOVERING = "RECOVERING"
NEEDS_TRIAGE = "NEEDS_TRIAGE"
ABORTED = "ABORTED"
SUCCEEDED = "SUCCEEDED"
TERMINAL_STATUSES = {"SUCCEEDED", "FAILED", "ABORTED", "INTERRUPTED"}


def status_of(execution: dict) -> str:
    """The status of a raw execution in one spelling: "Aborted" and "ABORTED" both read ABORTED.

    The raw execution GET returns the status under `overall_status`; `status` is read first
    for payloads that use that key.
    """
    raw = execution.get("status") or execution.get("overall_status") or ""
    return str(raw).upper().replace(" ", "_")


STUB_HTTP_TIMEOUT = 10
# Connect and read timeouts of the HTTP calls in teardown.
CLEANUP_HTTP_TIMEOUT = (5, 15)


class Deadline:
    """One time budget shared by the waits of a single test."""

    def __init__(self, seconds: float):
        self._end = time.monotonic() + seconds

    def remaining(self) -> float:
        """Seconds left, never below one so a wait still makes one poll."""
        return max(1.0, self._end - time.monotonic())


class McpStub:
    """The fake MCP service of the multi-pod stack, read from the harness host."""

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def is_healthy(self) -> bool:
        try:
            response = requests.get(
                f"{self.base_url}/health", timeout=STUB_HTTP_TIMEOUT
            )
        except requests.RequestException:
            return False
        return response.status_code == 200

    def calls(self, key: str, attempts: int = 3) -> int:
        """Number of calls the stub saw for `key`; a transient read error is retried."""
        for attempt in range(attempts):
            try:
                response = requests.get(
                    f"{self.base_url}/state", timeout=STUB_HTTP_TIMEOUT
                )
                response.raise_for_status()
                return (response.json().get(key) or {}).get("calls", 0)
            except (requests.RequestException, ValueError):
                if attempt == attempts - 1:
                    raise
                time.sleep(1)

    def wait_for_calls_above(self, key: str, floor: int, timeout: int) -> int:
        """Poll until the stub saw more than `floor` calls for `key`; return the count."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            count = self.calls(key)
            if count > floor:
                return count
            time.sleep(1)
        raise AssertionError(
            f"The stub saw no new call for {key!r} above {floor} within {timeout}s"
        )

    def settled_calls(self, key: str, quiet_seconds: int = 3, timeout: int = 30) -> int:
        """Count of calls once no new call came for `quiet_seconds`: an in-flight call has landed."""
        deadline = time.time() + timeout
        last = self.calls(key)
        while time.time() < deadline:
            time.sleep(quiet_seconds)
            current = self.calls(key)
            if current == last:
                return current
            last = current
        raise AssertionError(
            f"The call count of {key!r} did not settle within {timeout}s"
        )

    def assert_calls_stay(self, key: str, expected: int, seconds: int) -> None:
        """Fail when the call count of `key` differs from `expected` at any read within `seconds`."""
        deadline = time.monotonic() + seconds
        while True:
            count = self.calls(key)
            if count != expected:
                raise AssertionError(
                    f"The stub saw {count} calls for {key!r}, expected {expected} to stay"
                )
            if time.monotonic() >= deadline:
                return
            time.sleep(1)


class WorkflowRecoveryUtils:
    def __init__(self, client):
        self.client = client

    def _http(self) -> RequestHandler:
        return RequestHandler(API_DOMAIN, self.client.token, VERIFY_SSL)

    def create_stub_workflow(
        self,
        model: str,
        tool_args: dict,
        retry_policy: Optional[dict] = None,
    ):
        """Create a shared workflow whose middle step calls the stub tool with `tool_args`.

        Returns the saved workflow from the create answer (its `.id`), with no lookup by name,
        so the caller can register the id for cleanup as soon as the call returns.
        """
        return self.client.workflows.create_workflow(
            self._create_request(
                get_random_name(), stub_workflow_yaml(model, tool_args, retry_policy)
            )
        )

    @staticmethod
    def _create_request(name: str, yaml_config: str):
        return WorkflowCreateRequest(
            name=name,
            description="Workflow recovery check",
            project=PROJECT,
            mode=WorkflowMode.SEQUENTIAL,
            yaml_config=yaml_config,
            shared=True,
        )

    def start(self, workflow_id: str) -> str:
        """Start an execution and return its id, without waiting for it."""
        response = self._http().post(
            f"/v1/workflows/{workflow_id}/executions",
            json_data={"user_input": f"go; REQUEST_UUID: {uuid.uuid4()};"},
            stream=True,
        )
        assert response.status_code == 200, (
            f"Starting workflow {workflow_id} returned HTTP {response.status_code}: {response.text}"
        )
        return response.json()["execution_id"]

    def start_via_sdk(self, workflow_id: str) -> str:
        """Start an execution through the SDK and return its id, without waiting for it."""
        created = self.client.workflows.executions(workflow_id).create(
            user_input=f"go; REQUEST_UUID: {uuid.uuid4()};"
        )
        return created["execution_id"]

    def get_via_sdk(self, workflow_id: str, execution_id: str) -> dict:
        """The execution read through the SDK model, as a dict keyed like the raw GET."""
        execution = self.client.workflows.executions(workflow_id).get(execution_id)
        return execution.model_dump(mode="json", by_alias=True)

    @staticmethod
    def sdk_knows_recovery() -> bool:
        """Whether the installed SDK execution model carries the `recovery` object."""
        return "recovery" in WorkflowExecution.model_fields

    def get(self, workflow_id: str, execution_id: str) -> dict:
        """The execution as the single-execution GET returns it."""
        response = self._http().get(
            f"/v1/workflows/{workflow_id}/executions/{execution_id}"
        )
        assert response.status_code == 200, (
            f"Reading execution {execution_id} returned HTTP {response.status_code}: {response.text}"
        )
        return response.json()

    def list_executions(self, workflow_id: str) -> list:
        """The executions as the list GET returns them (raw JSON items)."""
        response = self._http().get(f"/v1/workflows/{workflow_id}/executions")
        assert response.status_code == 200, (
            f"Listing executions of {workflow_id} returned HTTP {response.status_code}: {response.text}"
        )
        body = response.json()
        return body if isinstance(body, list) else body.get("data", [])

    def list_item(self, workflow_id: str, execution_id: str) -> dict:
        """The one list item of this execution, as the list GET returns it."""
        ours = [
            item
            for item in self.list_executions(workflow_id)
            if item.get("execution_id") == execution_id
        ]
        assert len(ours) == 1, (
            f"Expected one list item for execution {execution_id}, got {len(ours)}"
        )
        return ours[0]

    def resume(self, workflow_id: str, execution_id: str) -> requests.Response:
        return self._http().put(
            f"/v1/workflows/{workflow_id}/executions/{execution_id}/resume",
            json_data=None,
        )

    def abort(self, workflow_id: str, execution_id: str) -> requests.Response:
        return self._http().put(
            f"/v1/workflows/{workflow_id}/executions/{execution_id}/abort",
            json_data=None,
        )

    def wait_for_status(
        self,
        workflow_id: str,
        execution_id: str,
        wanted: set,
        timeout: int,
        poll_interval: float = 1.0,
        on_poll: Optional[Callable[[dict], None]] = None,
        read: Optional[Callable[[str, str], dict]] = None,
    ) -> dict:
        """Poll until the status is in `wanted`, or in the terminal set, and return the execution.

        Fails when the timeout elapses first. A terminal status that is not wanted is
        returned too, so the caller's assertion names it. `read` replaces the raw GET, for
        example with `get_via_sdk`.

        The deadline is monotonic and is checked again after each read: a slow read that
        returns after the deadline is not accepted, even when its status is the wanted one.
        """
        read = read or self.get
        deadline = time.monotonic() + timeout
        last = {}
        while time.monotonic() < deadline:
            last = read(workflow_id, execution_id)
            if time.monotonic() > deadline:
                break
            if on_poll:
                on_poll(last)
            if status_of(last) in wanted | TERMINAL_STATUSES:
                return last
            time.sleep(poll_interval)
        raise AssertionError(
            f"Execution {execution_id} did not reach {sorted(wanted)} within {timeout}s; "
            f"last status {status_of(last)!r}"
        )

    def cleanup(self, workflow_id: str, execution_id: Optional[str]) -> None:
        """Abort a run that is still open, then delete the workflow. Never raises.

        A run that already ended (including one the test aborted) is not aborted again.
        Every HTTP call has a finite timeout, so a stalled backend cannot block teardown.
        """
        if execution_id and self._is_open(workflow_id, execution_id):
            self._bounded(
                "put",
                f"/v1/workflows/{workflow_id}/executions/{execution_id}/abort",
                json={},
            )
        self._bounded("delete", f"/v1/workflows/{workflow_id}")

    def _is_open(self, workflow_id: str, execution_id: str) -> bool:
        response = self._bounded(
            "get", f"/v1/workflows/{workflow_id}/executions/{execution_id}"
        )
        if response is None or response.status_code != 200:
            return False
        try:
            return status_of(response.json()) not in TERMINAL_STATUSES
        except ValueError:
            return False

    def _bounded(self, method: str, path: str, **kwargs):
        """One cleanup HTTP call with connect and read timeouts; returns None when it failed."""
        try:
            return requests.request(
                method,
                f"{API_DOMAIN.rstrip('/')}{path}",
                headers=self._http()._get_headers(),
                timeout=CLEANUP_HTTP_TIMEOUT,
                verify=VERIFY_SSL,
                **kwargs,
            )
        except requests.RequestException:
            return None
