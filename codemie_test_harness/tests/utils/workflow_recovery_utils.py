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

"""Raw HTTP helpers for the workflow recovery checks.

The pinned SDK does not know the recovery statuses (RECOVERING, NEEDS_TRIAGE) or the
`recovery` object, so every read of an execution here is a raw GET, and the stub that
plays the MCP service is read over plain HTTP.
"""

import time
import uuid
from typing import Callable, Optional

import requests
from codemie_sdk.models.workflow import WorkflowCreateRequest, WorkflowMode

from codemie_test_harness.tests import API_DOMAIN, PROJECT, VERIFY_SSL
from codemie_test_harness.tests.test_data.workflow_recovery_test_data import (
    stub_workflow_yaml,
)
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.http_utils import RequestHandler

RECOVERING = "RECOVERING"
NEEDS_TRIAGE = "NEEDS_TRIAGE"
ABORTED = "ABORTED"
TERMINAL_STATUSES = {"SUCCEEDED", "FAILED", "ABORTED", "INTERRUPTED"}


def status_of(execution: dict) -> str:
    """The status of a raw execution in one spelling: "Aborted" and "ABORTED" both read ABORTED.

    The raw execution GET returns the status under `overall_status`; `status` is read first
    for payloads that use that key.
    """
    raw = execution.get("status") or execution.get("overall_status") or ""
    return str(raw).upper().replace(" ", "_")


STUB_HTTP_TIMEOUT = 10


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


class WorkflowRecoveryUtils:
    def __init__(self, client):
        self.client = client

    def _http(self) -> RequestHandler:
        return RequestHandler(API_DOMAIN, self.client.token, VERIFY_SSL)

    def create_stub_workflow(self, model: str, tool_args: dict):
        """Create a shared workflow whose middle step calls the stub tool with `tool_args`."""
        workflow_name = get_random_name()
        self.client.workflows.create_workflow(
            self._create_request(workflow_name, stub_workflow_yaml(model, tool_args))
        )
        return self._find_by_name(workflow_name)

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

    def _find_by_name(self, name: str, timeout: int = 30):
        deadline = time.time() + timeout
        while time.time() < deadline:
            for workflow in self.client.workflows.list(per_page=200):
                if workflow.name == name:
                    return workflow
            time.sleep(1)
        raise TimeoutError(f"Workflow {name} did not appear within {timeout}s")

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
    ) -> dict:
        """Poll until the status is in `wanted`, or in the terminal set, and return the execution.

        Fails when the timeout elapses first. A terminal status that is not wanted is
        returned too, so the caller's assertion names it.
        """
        deadline = time.time() + timeout
        last = {}
        while time.time() < deadline:
            last = self.get(workflow_id, execution_id)
            if on_poll:
                on_poll(last)
            if status_of(last) in wanted | TERMINAL_STATUSES:
                return last
            time.sleep(poll_interval)
        raise AssertionError(
            f"Execution {execution_id} did not reach {sorted(wanted)} within {timeout}s; "
            f"last status {status_of(last)!r}"
        )

    def cleanup(self, workflow, execution_id: Optional[str]) -> None:
        """Abort a run that is still open, then delete the workflow. Never raises."""
        if execution_id:
            try:
                self.abort(workflow.id, execution_id)
            except Exception:
                pass
        try:
            self.client.workflows.delete(workflow.id)
        except Exception:
            pass
