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

"""Workflow recovery: step error handover and operator triage, checked through the API.

The checks need a stack where workflow recovery is on and the MCP service is the
stub of the multi-pod stack, so each test skips unless the harness setting
`WORKFLOW_RECOVERY_STUB_URL` (host URL of the stub, for example http://localhost:13000)
is set and the stub answers on `/health`.

Only the API contract is asserted: the statuses RECOVERING, NEEDS_TRIAGE and ABORTED, the
shape of the `recovery` object on the single-execution GET (absent on the list), the answers
of resume and abort. Reason texts, exact timings and log or metric names are not asserted.
"""

import time

import pytest
from hamcrest import (
    any_of,
    assert_that,
    equal_to,
    greater_than,
    has_item,
    has_length,
    instance_of,
    is_,
    is_in,
    is_not,
    less_than_or_equal_to,
)

from codemie_test_harness.tests.test_data.workflow_recovery_test_data import (
    RECOVERY_KEYS,
    RECOVERY_REASON_MAX_LENGTH,
    stub_arguments,
    stub_key,
)
from codemie_test_harness.tests.utils.credentials_manager import CredentialsManager
from codemie_test_harness.tests.utils.workflow_recovery_utils import (
    ABORTED,
    NEEDS_TRIAGE,
    RECOVERING,
    TERMINAL_STATUSES,
    McpStub,
    WorkflowRecoveryUtils,
    status_of,
)


# Seconds to wait for a run to reach NEEDS_TRIAGE or to end: handovers wait for retry delays.
def _recovery_timeout() -> int:
    raw = CredentialsManager.get_parameter("WORKFLOW_RECOVERY_TIMEOUT", "300")
    return int(raw) if str(raw).strip().isdigit() else 300


RECOVERY_TIMEOUT = _recovery_timeout()

# The stub holds a 429 for this long, so the Retry-After is far above the inline wait limit.
LONG_RATE_LIMIT_SECONDS = 60
# A 429 window that ends inside the inline wait limit.
SHORT_RATE_LIMIT_SECONDS = 5


@pytest.fixture(scope="module")
def mcp_stub():
    stub_url = CredentialsManager.get_parameter("WORKFLOW_RECOVERY_STUB_URL", "")
    if not stub_url:
        pytest.skip(
            "WORKFLOW_RECOVERY_STUB_URL is not set: needs a stack with workflow recovery on"
        )
    stub = McpStub(stub_url)
    if not stub.is_healthy():
        pytest.skip("the MCP stub of the multi-pod stack does not answer on /health")
    return stub


@pytest.fixture(scope="module")
def recovery_utils(client):
    return WorkflowRecoveryUtils(client)


@pytest.fixture
def run_stub_workflow(mcp_stub, recovery_utils, default_llm):
    """Factory `(tool_args) -> (workflow, execution_id)`: creates the workflow and starts a run.

    Every run still open at teardown is aborted and its workflow deleted.
    """
    started = []

    def _run(tool_args):
        workflow = recovery_utils.create_stub_workflow(default_llm.base_name, tool_args)
        entry = {"workflow": workflow, "execution_id": None}
        started.append(entry)
        entry["execution_id"] = recovery_utils.start(workflow.id)
        return workflow, entry["execution_id"]

    yield _run
    for entry in started:
        recovery_utils.cleanup(entry["workflow"], entry["execution_id"])


def _assert_recovery_object(execution: dict):
    """The `recovery` object has the five documented keys, each of them nullable."""
    recovery = execution.get("recovery")
    assert_that(recovery, instance_of(dict), "single GET carries a recovery object")
    assert_that(set(recovery), equal_to(RECOVERY_KEYS))
    reason = recovery["reason"]
    if reason is not None:
        assert_that(reason, instance_of(str))
        assert_that(len(reason), less_than_or_equal_to(RECOVERY_REASON_MAX_LENGTH))


def _assert_recovery_absent_on_list(recovery_utils, workflow_id, execution_id):
    items = recovery_utils.list_executions(workflow_id)
    ours = [item for item in items if item.get("execution_id") == execution_id]
    assert_that(ours, has_length(1), "the run is on the list")
    assert_that(
        "recovery" in ours[0], is_(False), "list items carry no recovery object"
    )


@pytest.mark.workflow
@pytest.mark.requires_setting("WORKFLOW_RECOVERY_STUB_URL")
@pytest.mark.api
def test_rate_limited_step_with_short_retry_after_is_retried_inline(
    run_stub_workflow, recovery_utils, mcp_stub
):
    key = stub_key("rl-short")
    workflow, execution_id = run_stub_workflow(
        stub_arguments("rate_limit_until", key, seconds=SHORT_RATE_LIMIT_SECONDS)
    )

    seen = set()
    final = recovery_utils.wait_for_status(
        workflow.id,
        execution_id,
        set(),
        timeout=RECOVERY_TIMEOUT,
        on_poll=lambda execution: seen.add(status_of(execution)),
    )

    assert_that(seen, is_not(has_item(RECOVERING)))
    assert_that(seen, is_not(has_item(NEEDS_TRIAGE)))
    assert_that(status_of(final), is_in(TERMINAL_STATUSES))
    assert_that(mcp_stub.calls(key), greater_than(1), "the stub saw a retry")


@pytest.mark.workflow
@pytest.mark.requires_setting("WORKFLOW_RECOVERY_STUB_URL")
@pytest.mark.api
def test_rate_limited_step_with_long_retry_after_is_handed_over_and_can_be_aborted(
    run_stub_workflow, recovery_utils
):
    workflow, execution_id = run_stub_workflow(
        stub_arguments(
            "rate_limit_until", stub_key("rl-long"), seconds=LONG_RATE_LIMIT_SECONDS
        )
    )

    recovering = recovery_utils.wait_for_status(
        workflow.id, execution_id, {RECOVERING}, timeout=RECOVERY_TIMEOUT
    )
    assert_that(status_of(recovering), equal_to(RECOVERING))
    _assert_recovery_object(recovering)
    _assert_recovery_absent_on_list(recovery_utils, workflow.id, execution_id)

    response = recovery_utils.abort(workflow.id, execution_id)
    assert_that(response.status_code, equal_to(200))
    aborted = recovery_utils.get(workflow.id, execution_id)
    assert_that(status_of(aborted), equal_to(ABORTED))


@pytest.mark.workflow
@pytest.mark.requires_setting("WORKFLOW_RECOVERY_STUB_URL")
@pytest.mark.api
def test_step_failing_with_503_stops_in_triage_and_operator_can_resume(
    run_stub_workflow, recovery_utils, mcp_stub
):
    key = stub_key("e503-resume")
    workflow, execution_id = run_stub_workflow(stub_arguments("always_503", key))

    triage = recovery_utils.wait_for_status(
        workflow.id, execution_id, {NEEDS_TRIAGE}, timeout=RECOVERY_TIMEOUT
    )
    assert_that(status_of(triage), equal_to(NEEDS_TRIAGE))
    _assert_recovery_object(triage)
    _assert_recovery_absent_on_list(recovery_utils, workflow.id, execution_id)

    calls_before_resume = mcp_stub.settled_calls(key)
    assert_that(calls_before_resume, greater_than(0), "the stub saw the failing step")
    response = recovery_utils.resume(workflow.id, execution_id)
    # 409 and 503 are documented answers of a resume that was not applied; 403 is not one for the owner.
    assert_that(
        response.status_code, any_of(equal_to(200), equal_to(409), equal_to(503))
    )
    if response.status_code == 200:
        # The resume launched the step again: the stub saw a new call.
        mcp_stub.wait_for_calls_above(
            key, calls_before_resume, timeout=RECOVERY_TIMEOUT
        )
        # The stub keeps answering 503, so the run does not end in a success.
        after = recovery_utils.wait_for_status(
            workflow.id,
            execution_id,
            {NEEDS_TRIAGE},
            timeout=RECOVERY_TIMEOUT,
        )
        assert_that(
            status_of(after), is_in({NEEDS_TRIAGE} | TERMINAL_STATUSES - {"SUCCEEDED"})
        )


@pytest.mark.workflow
@pytest.mark.requires_setting("WORKFLOW_RECOVERY_STUB_URL")
@pytest.mark.api
def test_step_failing_with_503_stops_in_triage_and_operator_can_abort(
    run_stub_workflow, recovery_utils, mcp_stub
):
    key = stub_key("e503-abort")
    workflow, execution_id = run_stub_workflow(stub_arguments("always_503", key))

    triage = recovery_utils.wait_for_status(
        workflow.id, execution_id, {NEEDS_TRIAGE}, timeout=RECOVERY_TIMEOUT
    )
    assert_that(status_of(triage), equal_to(NEEDS_TRIAGE))

    response = recovery_utils.abort(workflow.id, execution_id)
    assert_that(response.status_code, equal_to(200))
    aborted = recovery_utils.get(workflow.id, execution_id)
    assert_that(status_of(aborted), equal_to(ABORTED))

    # Nothing launches the step again once the run is aborted.
    calls_after_abort = mcp_stub.settled_calls(key)
    assert_that(calls_after_abort, greater_than(0), "the stub saw the failing step")
    time.sleep(10)
    assert_that(mcp_stub.calls(key), equal_to(calls_after_abort))
