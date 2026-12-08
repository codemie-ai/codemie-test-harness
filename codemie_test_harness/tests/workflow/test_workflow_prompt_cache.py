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

"""``disable_cache`` on workflow execution and resume, for Claude prompt caching on Bedrock.

The execution's ``tokens_usage`` reports what the provider did: ``cache_creation_tokens``
is above 0 only when the agent's request carried a cache checkpoint. Every workflow gets a
run-unique system prompt over the provider's minimum cacheable length, so no earlier run's
cache or the platform's response cache can answer the request.
"""

import uuid

import pytest
from codemie_sdk.models.workflow import ExecutionStatus
from hamcrest import assert_that, equal_to, greater_than, has_entries

from codemie_test_harness.tests.enums.model_types import ModelTypes
from codemie_test_harness.tests.test_data.llm_test_data import AWS_ENVS
from codemie_test_harness.tests.utils.env_resolver import get_environment
from codemie_test_harness.tests.utils.yaml_utils import (
    AssistantModel,
    StateModel,
    WorkflowYamlModel,
)

_SKIP_REASON = "Needs a Bedrock environment (AWS_ENVS in llm_test_data.py)"

_AGENT_STATE = "answer"

# Over the 1024-token minimum Claude Sonnet needs before a prefix is cached.
_STABLE_CONTEXT_BLOCK = (
    "Reference material, do not repeat it: "
    + "The quick brown fox jumps over the lazy dog. " * 400
)


def _claude_agent_workflow(interrupt_before: bool = False) -> WorkflowYamlModel:
    """One Claude agent state; with ``interrupt_before`` the run pauses before it."""
    return WorkflowYamlModel(
        enable_summarization_node=False,
        assistants=[
            AssistantModel(
                id="claude_agent",
                model=ModelTypes.CLAUDE_4_5_SONNET.value,
                system_prompt=f"Run {uuid.uuid4()}.\n\n{_STABLE_CONTEXT_BLOCK}",
            )
        ],
        states=[
            StateModel(
                id=_AGENT_STATE,
                assistant_id="claude_agent",
                task="Reply with the word OK.",
                interrupt_before=interrupt_before or None,
            )
        ],
    )


def _assert_caching(tokens_usage: dict, caching_expected: bool, reason: str):
    # input_tokens > 0 shows the agent reached the provider rather than a response cache.
    assert_that(tokens_usage.get("input_tokens") or 0, greater_than(0))
    if caching_expected:
        assert_that(
            tokens_usage.get("cache_creation_tokens", 0), greater_than(0), reason
        )
    else:
        assert_that(
            tokens_usage,
            has_entries(cache_creation_tokens=equal_to(0), cached_tokens=equal_to(0)),
            reason,
        )


@pytest.mark.parametrize(
    "disable_cache", [True, False], ids=["cache_disabled", "cache_enabled"]
)
@pytest.mark.skipif(get_environment() not in AWS_ENVS, reason=_SKIP_REASON)
@pytest.mark.workflow
@pytest.mark.llm
@pytest.mark.api
def test_workflow_execution_disable_cache_flag_controls_prompt_caching(
    workflow_utils, yaml_workflow, disable_cache
):
    """The ``disable_cache`` flag of a workflow execution request reaches the
    agent's LLM calls (AC-6, workflow execution).

    # @case claude-prompt-cache-callback-removes-checkpoints_TC_009
    """
    workflow = yaml_workflow(_claude_agent_workflow())

    execution_id = workflow_utils.start_execution_with_disable_cache(
        workflow.id, "go", disable_cache=disable_cache
    )
    execution = workflow_utils.wait_for_execution_to_stop(
        workflow.id,
        execution_id,
        stop_statuses=workflow_utils.FINISHED_EXECUTION_STATUSES,
    )

    assert_that(execution.status, equal_to(ExecutionStatus.SUCCEEDED))
    _assert_caching(
        workflow_utils.get_execution_tokens_usage(workflow.id, execution_id),
        caching_expected=not disable_cache,
        reason=f"an execution started with disable_cache={disable_cache}",
    )


@pytest.mark.parametrize(
    "start_disable_cache, resume_disable_cache",
    [
        pytest.param(False, True, id="started_enabled_resumed_disabled"),
        pytest.param(True, False, id="started_disabled_resumed_enabled"),
    ],
)
@pytest.mark.skipif(get_environment() not in AWS_ENVS, reason=_SKIP_REASON)
@pytest.mark.workflow
@pytest.mark.llm
@pytest.mark.api
def test_resume_honors_its_own_disable_cache_flag(
    workflow_utils, yaml_workflow, start_disable_cache, resume_disable_cache
):
    """Resuming an interrupted execution applies the resume request's own
    ``disable_cache`` query flag, not the one the execution was started with (AC-6, resume).

    # @case claude-prompt-cache-callback-removes-checkpoints_TC_005
    """
    workflow = yaml_workflow(_claude_agent_workflow(interrupt_before=True))
    execution_id = workflow_utils.start_execution_with_disable_cache(
        workflow.id, "go", disable_cache=start_disable_cache
    )
    paused = workflow_utils.wait_for_execution_to_stop(workflow.id, execution_id)
    assert_that(paused.status, equal_to(ExecutionStatus.INTERRUPTED))

    workflow_utils.resume_execution_with_disable_cache(
        workflow.id, execution_id, disable_cache=resume_disable_cache
    )
    execution = workflow_utils.wait_for_execution_to_stop(
        workflow.id,
        execution_id,
        stop_statuses=workflow_utils.FINISHED_EXECUTION_STATUSES,
    )

    assert_that(execution.status, equal_to(ExecutionStatus.SUCCEEDED))
    _assert_caching(
        workflow_utils.get_execution_tokens_usage(workflow.id, execution_id),
        caching_expected=not resume_disable_cache,
        reason=(
            f"an execution started with disable_cache={start_disable_cache} and "
            f"resumed with disable_cache={resume_disable_cache} follows the resume flag"
        ),
    )
