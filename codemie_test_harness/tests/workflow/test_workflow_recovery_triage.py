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
is set, the stub answers on `/health` and the stand reports the workflow recovery feature
as enabled on `/v1/config`.

Only the API contract is asserted: the statuses RECOVERING, NEEDS_TRIAGE and ABORTED, the
shape of the `recovery` object on the single-execution GET, the `recovery` key of every list item
(the triage reason for NEEDS_TRIAGE, null once the run succeeded or was aborted), the answers
of resume and abort. Reason texts, exact timings and log or metric names are not asserted.
"""

import time
from datetime import datetime

import pytest
from hamcrest import (
    assert_that,
    equal_to,
    greater_than,
    has_item,
    instance_of,
    is_,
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
    SUCCEEDED,
    Deadline,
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
# One attempt, so the first failure of the step is not retried.
SINGLE_ATTEMPT_RETRY_POLICY = {
    "max_attempts": 1,
    "initial_interval": 1,
    "backoff_factor": 1,
    "max_interval": 1,
}


# How long the stub call count must stay fixed after an abort.
ABORT_OBSERVATION_SECONDS = 10

# One budget for every wait of the resume case, which waits three times.
RESUME_BUDGET = 2 * RECOVERY_TIMEOUT
# The pytest limit of one test covers its waits plus setup and observation time.
TEST_TIMEOUT = RECOVERY_TIMEOUT + 120

RECOVERY_CAPABILITY = "features:workflowRecovery"

# Recovery needs the enterprise package, so the enterprise preset selects these checks.
# The capability gate sits on the live tests only: the checks of the helpers need no stand.
pytestmark = [
    pytest.mark.enterprise,
    pytest.mark.timeout(TEST_TIMEOUT),
]
requires_recovery = pytest.mark.requires_capability(RECOVERY_CAPABILITY)


@pytest.fixture(scope="module")
def mcp_stub(resolver_runtime_capabilities):
    stub_url = CredentialsManager.get_parameter("WORKFLOW_RECOVERY_STUB_URL", "")
    if not stub_url:
        pytest.skip(
            "WORKFLOW_RECOVERY_STUB_URL is not set: needs a stack with workflow recovery on"
        )
    stub = McpStub(stub_url)
    if not stub.is_healthy():
        pytest.skip("the MCP stub of the multi-pod stack does not answer on /health")
    # The capability comes from the one /v1/config read of the session, not a second request.
    if not resolver_runtime_capabilities.get(RECOVERY_CAPABILITY):
        pytest.skip("workflow recovery is off on this stand (/v1/config)")
    return stub


@pytest.fixture(scope="module")
def recovery_utils(client):
    return WorkflowRecoveryUtils(client)


@pytest.fixture
def run_stub_workflow(mcp_stub, recovery_utils, default_llm):
    """Factory `(tool_args, retry_policy=None, via_sdk=False) -> (workflow, execution_id)`.

    The workflow id is registered for cleanup as soon as the create call returns. At teardown a
    run that is still open is aborted once, runs that ended are left as they are, and the workflow
    is deleted.
    """
    started = []

    def _run(tool_args, retry_policy=None, via_sdk=False):
        workflow = recovery_utils.create_stub_workflow(
            default_llm.base_name, tool_args, retry_policy
        )
        entry = {"workflow_id": workflow.id, "execution_id": None}
        started.append(entry)
        start = recovery_utils.start_via_sdk if via_sdk else recovery_utils.start
        entry["execution_id"] = start(workflow.id)
        return workflow, entry["execution_id"]

    yield _run
    for entry in started:
        recovery_utils.cleanup(entry["workflow_id"], entry["execution_id"])


def _assert_iso_datetime(value, field):
    assert_that(value, instance_of(str), f"{field} is a string")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise AssertionError(f"{field} is not an ISO date-time: {value!r}")


def _assert_recovery_object(execution: dict):
    """The `recovery` object has the five documented keys; each is null or well formed."""
    recovery = execution.get("recovery")
    assert_that(recovery, instance_of(dict), "single GET carries a recovery object")
    assert_that(set(recovery), equal_to(RECOVERY_KEYS))
    reason = recovery["reason"]
    if reason is not None:
        assert_that(reason, instance_of(str))
        assert_that(len(reason), less_than_or_equal_to(RECOVERY_REASON_MAX_LENGTH))
    if recovery["interrupted_step"] is not None:
        assert_that(recovery["interrupted_step"], instance_of(str))
    attempt = recovery["attempt"]
    if attempt is not None:
        # bool is an int in Python and is not an attempt number.
        assert_that(attempt, instance_of(int))
        assert_that(isinstance(attempt, bool), is_(False), "attempt is not a bool")
    for field in ("last_checkpoint_at", "computed_next_attempt_at"):
        if recovery[field] is not None:
            _assert_iso_datetime(recovery[field], field)


WELL_FORMED_RECOVERY = {
    "reason": None,
    "interrupted_step": "step2",
    "attempt": 1,
    "last_checkpoint_at": "2026-12-16T10:00:00Z",
    "computed_next_attempt_at": "2026-12-16T10:01:00+00:00",
}


@pytest.mark.workflow
@pytest.mark.api
def test_recovery_object_check_accepts_well_formed_and_null_values():
    _assert_recovery_object({"recovery": WELL_FORMED_RECOVERY})
    _assert_recovery_object({"recovery": dict.fromkeys(RECOVERY_KEYS)})


@pytest.mark.workflow
@pytest.mark.api
@pytest.mark.parametrize(
    "field,bad_value",
    [
        ("interrupted_step", ["step2"]),
        ("attempt", {"n": 1}),
        ("attempt", True),
        ("last_checkpoint_at", "not-a-date"),
        ("computed_next_attempt_at", 1765879200),
    ],
)
def test_recovery_object_check_rejects_malformed_value(field, bad_value):
    with pytest.raises(AssertionError):
        _assert_recovery_object(
            {"recovery": {**WELL_FORMED_RECOVERY, field: bad_value}}
        )


@pytest.mark.workflow
@pytest.mark.api
def test_wait_for_status_accepts_an_on_time_read():
    utils = WorkflowRecoveryUtils(client=None)
    execution = utils.wait_for_status(
        "wf",
        "ex",
        {NEEDS_TRIAGE},
        timeout=5,
        read=lambda *_: {"overall_status": "NEEDS_TRIAGE"},
    )
    assert_that(status_of(execution), equal_to(NEEDS_TRIAGE))


@pytest.mark.workflow
@pytest.mark.api
def test_wait_for_status_rejects_a_read_that_returns_after_the_deadline():
    utils = WorkflowRecoveryUtils(client=None)

    def slow_read(*_):
        time.sleep(0.6)
        return {"overall_status": "NEEDS_TRIAGE"}

    with pytest.raises(AssertionError, match="did not reach"):
        utils.wait_for_status("wf", "ex", {NEEDS_TRIAGE}, timeout=0.3, read=slow_read)


class _ScriptedStub(McpStub):
    """A stub whose call count follows a script, then stays on its last value."""

    def __init__(self, counts):
        super().__init__("http://unused")
        self._counts = list(counts)

    def calls(self, key, attempts=3):
        return self._counts.pop(0) if len(self._counts) > 1 else self._counts[0]


@pytest.mark.workflow
@pytest.mark.api
def test_assert_calls_stay_accepts_a_fixed_count(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda _: None)
    _ScriptedStub([2, 2, 2]).assert_calls_stay("k", 2, seconds=0.01)


@pytest.mark.workflow
@pytest.mark.api
@pytest.mark.parametrize(
    "counts", [[2, 3, 3, 3], [3, 3], [2, 2, 3]], ids=["at-once", "before", "late"]
)
def test_assert_calls_stay_rejects_any_change_of_the_count(monkeypatch, counts):
    monkeypatch.setattr(time, "sleep", lambda _: None)
    with pytest.raises(AssertionError, match="expected 2 to stay"):
        _ScriptedStub(counts).assert_calls_stay("k", 2, seconds=0.01)


@pytest.mark.workflow
@pytest.mark.api
def test_wait_for_status_returns_a_failed_end_so_the_wanted_status_check_fails():
    utils = WorkflowRecoveryUtils(client=None)
    execution = utils.wait_for_status(
        "wf", "ex", {SUCCEEDED}, timeout=5, read=lambda *_: {"overall_status": "Failed"}
    )
    with pytest.raises(AssertionError):
        assert_that(status_of(execution), equal_to(SUCCEEDED))


def _assert_list_item_shows_triage_reason(item: dict, reason):
    """A list item of a run in NEEDS_TRIAGE carries the same reason as the single GET.

    The list view comes from the row only, so the record fields stay null on it.
    """
    assert_that("recovery" in item, is_(True), "list items carry the recovery key")
    recovery = item["recovery"]
    assert_that(
        recovery, instance_of(dict), "a triaged list item has a recovery object"
    )
    assert_that(
        recovery.get("reason"), equal_to(reason), "list reason is the triage reason"
    )
    assert_that(recovery.get("interrupted_step"), equal_to(None))
    assert_that(recovery.get("computed_next_attempt_at"), equal_to(None))


def _assert_list_item_has_no_recovery(item: dict):
    """A list item of a run that is not in triage carries `recovery: null`, the key present."""
    assert_that("recovery" in item, is_(True), "list items carry the recovery key")
    assert_that(item["recovery"], equal_to(None))


def _assert_triage_reason_on_list(recovery_utils, workflow_id, execution_id, triage):
    """Read the list and check that its item shows the reason the single GET gave."""
    reason = triage["recovery"]["reason"]
    assert_that(reason, instance_of(str), "the triaged run has a reason")
    item = recovery_utils.list_item(workflow_id, execution_id)
    _assert_list_item_shows_triage_reason(item, reason)


def _assert_recovering_list_item_has_no_reason(item: dict):
    """In RECOVERING the list item has the recovery key; a triage reason is set only in NEEDS_TRIAGE."""
    assert_that("recovery" in item, is_(True), "list items carry the recovery key")
    if item["recovery"] is not None:
        assert_that(item["recovery"].get("reason"), equal_to(None))


def _assert_no_recovery_on_list(recovery_utils, workflow_id, execution_id):
    _assert_list_item_has_no_recovery(
        recovery_utils.list_item(workflow_id, execution_id)
    )


TRIAGE_ITEM = {
    "execution_id": "ex",
    "recovery": {
        "reason": "step_error",
        "interrupted_step": None,
        "attempt": 1,
        "last_checkpoint_at": None,
        "computed_next_attempt_at": None,
    },
}


@pytest.mark.workflow
@pytest.mark.api
def test_list_item_checks_accept_a_well_formed_item():
    _assert_list_item_shows_triage_reason(TRIAGE_ITEM, "step_error")
    _assert_list_item_has_no_recovery({"execution_id": "ex", "recovery": None})


@pytest.mark.workflow
@pytest.mark.api
@pytest.mark.parametrize(
    "item",
    [
        {"execution_id": "ex"},
        {"execution_id": "ex", "recovery": None},
        {
            "execution_id": "ex",
            "recovery": {**TRIAGE_ITEM["recovery"], "reason": "other"},
        },
        {"execution_id": "ex", "recovery": {**TRIAGE_ITEM["recovery"], "reason": None}},
        {
            "execution_id": "ex",
            "recovery": {**TRIAGE_ITEM["recovery"], "interrupted_step": "step2"},
        },
        {
            "execution_id": "ex",
            "recovery": {
                **TRIAGE_ITEM["recovery"],
                "computed_next_attempt_at": "2026-12-16T10:00:00Z",
            },
        },
    ],
    ids=[
        "no-key",
        "null",
        "other-reason",
        "null-reason",
        "step-set",
        "next-attempt-set",
    ],
)
def test_list_triage_check_rejects_a_forged_item(item):
    with pytest.raises(AssertionError):
        _assert_list_item_shows_triage_reason(item, "step_error")


@pytest.mark.workflow
@pytest.mark.api
@pytest.mark.parametrize(
    "item",
    [
        {"execution_id": "ex"},
        {"execution_id": "ex", "recovery": TRIAGE_ITEM["recovery"]},
    ],
    ids=["no-key", "with-recovery"],
)
def test_list_no_recovery_check_rejects_a_forged_item(item):
    with pytest.raises(AssertionError):
        _assert_list_item_has_no_recovery(item)


@pytest.mark.workflow
@requires_recovery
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
        {SUCCEEDED},
        timeout=RECOVERY_TIMEOUT,
        on_poll=lambda execution: seen.add(status_of(execution)),
    )

    assert_that(seen, is_not(has_item(RECOVERING)))
    assert_that(seen, is_not(has_item(NEEDS_TRIAGE)))
    # The rate limit clears inside the inline wait, so the controlled workflow succeeds: any
    # other end, FAILED included, means the retry did not recover.
    assert_that(status_of(final), equal_to(SUCCEEDED))
    _assert_no_recovery_on_list(recovery_utils, workflow.id, execution_id)
    assert_that(mcp_stub.calls(key), greater_than(1), "the stub saw a retry")


@pytest.mark.workflow
@requires_recovery
@pytest.mark.requires_setting("WORKFLOW_RECOVERY_STUB_URL")
@pytest.mark.api
def test_rate_limited_step_with_long_retry_after_is_handed_over_and_can_be_aborted(
    run_stub_workflow, recovery_utils, mcp_stub
):
    key = stub_key("rl-long")
    workflow, execution_id = run_stub_workflow(
        stub_arguments("rate_limit_until", key, seconds=LONG_RATE_LIMIT_SECONDS)
    )

    recovering = recovery_utils.wait_for_status(
        workflow.id, execution_id, {RECOVERING}, timeout=RECOVERY_TIMEOUT
    )
    assert_that(status_of(recovering), equal_to(RECOVERING))
    _assert_recovery_object(recovering)
    # The handover comes from the stub step, not from a failure of the assistant step before it:
    # the stub saw a call for this run, and the interrupted step is the stub step when named.
    assert_that(
        mcp_stub.calls(key), greater_than(0), "the stub saw the rate-limited call"
    )
    interrupted_step = recovering["recovery"]["interrupted_step"]
    if interrupted_step is not None:
        assert_that(interrupted_step, equal_to("step2"))
    _assert_recovering_list_item_has_no_reason(
        recovery_utils.list_item(workflow.id, execution_id)
    )

    response = recovery_utils.abort(workflow.id, execution_id)
    assert_that(response.status_code, equal_to(200))
    aborted = recovery_utils.get(workflow.id, execution_id)
    assert_that(status_of(aborted), equal_to(ABORTED))
    _assert_no_recovery_on_list(recovery_utils, workflow.id, execution_id)


@pytest.mark.workflow
@requires_recovery
@pytest.mark.requires_setting("WORKFLOW_RECOVERY_STUB_URL")
@pytest.mark.api
@pytest.mark.timeout(RESUME_BUDGET + 120)
def test_step_failing_with_503_stops_in_triage_and_operator_can_resume(
    run_stub_workflow, recovery_utils, mcp_stub
):
    deadline = Deadline(RESUME_BUDGET)
    key = stub_key("e503-resume")
    workflow, execution_id = run_stub_workflow(stub_arguments("always_503", key))

    triage = recovery_utils.wait_for_status(
        workflow.id, execution_id, {NEEDS_TRIAGE}, timeout=deadline.remaining()
    )
    assert_that(status_of(triage), equal_to(NEEDS_TRIAGE))
    _assert_recovery_object(triage)
    _assert_triage_reason_on_list(recovery_utils, workflow.id, execution_id, triage)

    calls_before_resume = mcp_stub.settled_calls(key)
    assert_that(calls_before_resume, greater_than(0), "the stub saw the failing step")
    response = recovery_utils.resume(workflow.id, execution_id)
    # The owner resumes a run that waits in NEEDS_TRIAGE: the answer is 200, no other.
    assert_that(response.status_code, equal_to(200), response.text)

    # The resume launched the step again: the stub saw a new call. The run left NEEDS_TRIAGE
    # before that call, so the status read below is a new triage and not the one before the resume.
    mcp_stub.wait_for_calls_above(
        key, calls_before_resume, timeout=deadline.remaining()
    )
    after = recovery_utils.wait_for_status(
        workflow.id, execution_id, {NEEDS_TRIAGE}, timeout=deadline.remaining()
    )
    # The stub keeps answering 503, so the run stops in triage again and does not succeed.
    assert_that(status_of(after), equal_to(NEEDS_TRIAGE))
    _assert_recovery_object(after)
    _assert_triage_reason_on_list(recovery_utils, workflow.id, execution_id, after)


def _check_single_attempt_stops_in_triage_with_a_reason(
    run_stub_workflow, recovery_utils, mcp_stub, via_sdk
):
    key = stub_key("is-error")
    workflow, execution_id = run_stub_workflow(
        stub_arguments("is_error", key),
        retry_policy=SINGLE_ATTEMPT_RETRY_POLICY,
        via_sdk=via_sdk,
    )

    triage = recovery_utils.wait_for_status(
        workflow.id,
        execution_id,
        {NEEDS_TRIAGE},
        timeout=RECOVERY_TIMEOUT,
        read=recovery_utils.get_via_sdk if via_sdk else None,
    )
    assert_that(status_of(triage), equal_to(NEEDS_TRIAGE))
    _assert_recovery_object(triage)
    # Only that a reason is given, not its text: the reason texts are not part of the contract.
    reason = triage["recovery"]["reason"]
    assert_that(reason, instance_of(str))
    assert_that(len(reason), greater_than(0))
    _assert_triage_reason_on_list(recovery_utils, workflow.id, execution_id, triage)
    assert_that(mcp_stub.settled_calls(key), equal_to(1), "one attempt, no retry")


@pytest.mark.workflow
@requires_recovery
@pytest.mark.requires_setting("WORKFLOW_RECOVERY_STUB_URL")
@pytest.mark.api
def test_tool_error_result_with_single_attempt_stops_in_triage_with_a_reason(
    run_stub_workflow, recovery_utils, mcp_stub
):
    # Started and read over plain HTTP: the pinned SDK execution model has no `recovery` field.
    _check_single_attempt_stops_in_triage_with_a_reason(
        run_stub_workflow, recovery_utils, mcp_stub, via_sdk=False
    )


@pytest.mark.workflow
@requires_recovery
@pytest.mark.requires_setting("WORKFLOW_RECOVERY_STUB_URL")
@pytest.mark.api
def test_tool_error_result_with_single_attempt_stops_in_triage_with_a_reason_via_sdk(
    run_stub_workflow, recovery_utils, mcp_stub
):
    # The same check through the SDK model; it skips until the pin carries `recovery`.
    if not recovery_utils.sdk_knows_recovery():
        pytest.skip(
            "until the SDK pin with recovery: the installed codemie-sdk has no `recovery` "
            "on the execution model"
        )
    _check_single_attempt_stops_in_triage_with_a_reason(
        run_stub_workflow, recovery_utils, mcp_stub, via_sdk=True
    )


@pytest.mark.workflow
@requires_recovery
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
    _assert_triage_reason_on_list(recovery_utils, workflow.id, execution_id, triage)

    # The count is taken before the abort, once the run waits in triage: a retry that starts
    # right after the abort is then a change of this fixed count and not a new baseline.
    calls_before_abort = mcp_stub.settled_calls(key)
    assert_that(calls_before_abort, greater_than(0), "the stub saw the failing step")

    response = recovery_utils.abort(workflow.id, execution_id)
    assert_that(response.status_code, equal_to(200))
    aborted = recovery_utils.get(workflow.id, execution_id)
    assert_that(status_of(aborted), equal_to(ABORTED))
    _assert_no_recovery_on_list(recovery_utils, workflow.id, execution_id)

    # Nothing launches the step again once the run is aborted: no increase through the end.
    mcp_stub.assert_calls_stay(
        key, calls_before_abort, seconds=ABORT_OBSERVATION_SECONDS
    )
