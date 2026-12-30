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

"""Test data for the workflow recovery checks: stub arguments and the workflow built around the stub tool."""

import uuid
from typing import Optional

from codemie_test_harness.tests.utils.yaml_utils import (
    AssistantModel,
    StateModel,
    ToolModel,
    WorkflowYamlModel,
    prepare_yaml_content,
)

STUB_TOOL_NAME = "stub_tool"

# Keys of the `recovery` object on the single-execution GET. Every value may be null.
RECOVERY_KEYS = {
    "reason",
    "interrupted_step",
    "attempt",
    "last_checkpoint_at",
    "computed_next_attempt_at",
}

# The API caps the reason text at this many characters.
RECOVERY_REASON_MAX_LENGTH = 200


def stub_key(prefix: str) -> str:
    """A counter key no other run shares: the stub keeps one state per key."""
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def stub_arguments(mode: str, key: str, **extra) -> dict:
    """Arguments of the stub tool: the mode, its counter key and the mode's own options."""
    return {"mode": mode, "key": key, **extra}


def stub_workflow_yaml(
    model: str, tool_args: dict, retry_policy: Optional[dict] = None
) -> str:
    """Three steps: an assistant step, the stub tool step, an assistant step.

    `retry_policy` is set on the stub tool step only; without it the step keeps the default policy.
    """
    workflow_yaml = WorkflowYamlModel(
        enable_summarization_node=False,
        assistants=[
            AssistantModel(
                id="a1",
                model=model,
                system_prompt="Answer with one short sentence.",
            )
        ],
        tools=[
            ToolModel(
                id="t1",
                tool=STUB_TOOL_NAME,
                tool_args=tool_args,
                mcp_server={
                    "name": "stub",
                    "enabled": True,
                    "config": {"command": "npx", "args": ["-y", "stub"]},
                },
            )
        ],
        states=[
            StateModel(
                id="step1",
                assistant_id="a1",
                task='Say "step 1 done"',
                next={"state_id": "step2"},
            ),
            StateModel(
                id="step2",
                tool_id="t1",
                retry_policy=retry_policy,
                next={"state_id": "step3"},
            ),
            StateModel(
                id="step3",
                assistant_id="a1",
                task='Say "step 3 done"',
                next={"state_id": "end"},
            ),
        ],
    )
    return prepare_yaml_content(workflow_yaml.model_dump(exclude_none=True))
