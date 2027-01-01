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

"""Assistants and workflows a test creates as another user, deleted after the test.

The owner deletes them; when the owner no longer can (a member who left the project), the
admin does.
"""

from typing import Optional

from codemie_sdk import CodeMieClient
from codemie_sdk.models.assistant import Assistant
from codemie_sdk.models.workflow import (
    ExecutionStatus,
    Workflow,
    WorkflowExecution,
    WorkflowMode,
)
from codemie_sdk.models.workflow_state import WorkflowExecutionStatusEnum

from codemie_test_harness.tests.utils.assistant_utils import AssistantUtils
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.logger_util import setup_logger
from codemie_test_harness.tests.utils.workflow_utils import WorkflowUtils
from codemie_test_harness.tests.utils.yaml_utils import (
    AssistantModel,
    StateModel,
    WorkflowYamlModel,
    prepare_yaml_content,
)

logger = setup_logger(__name__)

WORKFLOW_ASSISTANT_ID = "helper"
SHORT_ANSWER_PROMPT = "Reply with one short sentence."

# Upper bound for one LLM step.
WORKFLOW_RUN_TIMEOUT = 180

# Upper bound for a run refused for lack of an allowed model: the platform retries the refusal
# and fails the run after about 270 s.
REFUSED_RUN_TIMEOUT = 330

# pytest-timeout of a test with such a run: the wait plus creating and limiting its assets.
REFUSED_RUN_TEST_TIMEOUT = 720


def _delete(kind: str, asset_id: str, *attempts) -> None:
    """Call the attempts until one succeeds; log an error when none does."""
    errors = []
    for attempt in attempts:
        try:
            attempt()
            return
        except Exception as error:
            errors.append(error)
    logger.error(f"Failed to delete {kind} {asset_id}: {errors}")


class MemberAssistants:
    """Creates assistants as any user; ``delete_all`` removes them with their conversations."""

    def __init__(self, admin_client: CodeMieClient):
        self._admin = AssistantUtils(admin_client)
        self._created: list[tuple[AssistantUtils, Assistant]] = []

    def create(self, owner: CodeMieClient, model: str, project: str, **kwargs):
        utils = AssistantUtils(owner)
        assistant = utils.create_assistant(
            llm_model_type=model, project_name=project, **kwargs
        )
        self._created.append((utils, assistant))
        return assistant

    def delete_all(self) -> None:
        for utils, assistant in reversed(self._created):
            _delete(
                "assistant",
                assistant.id,
                lambda: utils.delete_assistant(assistant),
                lambda: self._admin.delete_assistant(assistant),
            )


def one_assistant_yaml(model: str, assistant_id: Optional[str] = None) -> str:
    """YAML of a workflow with one state.

    The assistant is defined in the workflow, or is the stored one ``assistant_id`` names.
    There is no summarization step, so nothing but the assistant picks a model.
    """
    system_prompt = None if assistant_id else "Act as a helpful assistant"
    workflow = WorkflowYamlModel(
        enable_summarization_node=False,
        assistants=[
            AssistantModel(
                id=WORKFLOW_ASSISTANT_ID,
                model=model,
                assistant_id=assistant_id,
                system_prompt=system_prompt,
            )
        ],
        states=[
            StateModel(
                id=WORKFLOW_ASSISTANT_ID,
                assistant_id=WORKFLOW_ASSISTANT_ID,
                task=SHORT_ANSWER_PROMPT,
            )
        ],
    )
    return prepare_yaml_content(workflow.model_dump(exclude_none=True))


class MemberWorkflows:
    """Creates and runs one-assistant workflows as any user; ``delete_all`` removes them.

    A workflow is remembered by its name before the request, so one whose creation should
    have been refused is deleted as well.
    """

    def __init__(self, admin_client: CodeMieClient):
        self._admin = WorkflowUtils(admin_client)
        self._requested: list[tuple[WorkflowUtils, str]] = []

    def create(
        self,
        owner: CodeMieClient,
        model: str,
        project: str,
        assistant_id: Optional[str] = None,
        name: Optional[str] = None,
        shared: bool = False,
    ) -> Workflow:
        """Create the workflow and return it; a refused creation raises HTTPError."""
        utils, name = WorkflowUtils(owner), name or get_random_name()
        self._requested.append((utils, name))
        return utils.create_workflow(
            workflow_type=WorkflowMode.SEQUENTIAL,
            workflow_yaml=one_assistant_yaml(model, assistant_id),
            workflow_name=name,
            project_name=project,
            shared=shared,
        )

    @staticmethod
    def run(
        runner: CodeMieClient, workflow_id: str, timeout: int = WORKFLOW_RUN_TIMEOUT
    ) -> WorkflowExecution:
        """Run the workflow as a user and return the execution once it succeeded or failed."""
        created = runner.workflows.executions(workflow_id).create(
            user_input=get_random_name()
        )
        return MemberWorkflows.wait_for_end(
            runner, workflow_id, created["execution_id"], timeout
        )

    @staticmethod
    def wait_for_end(
        runner: CodeMieClient,
        workflow_id: str,
        execution_id: str,
        timeout: int = WORKFLOW_RUN_TIMEOUT,
    ) -> WorkflowExecution:
        execution = WorkflowUtils.poll_execution_until_status(
            runner.workflows.executions(workflow_id),
            execution_id,
            {ExecutionStatus.SUCCEEDED, ExecutionStatus.FAILED},
            timeout=timeout,
            poll_interval=1,
        )
        if execution is None:
            raise TimeoutError(f"execution {execution_id} did not end in {timeout}s")
        return execution

    @staticmethod
    def failed_output(runner: CodeMieClient, execution: WorkflowExecution) -> str:
        """The outputs of the failed states of an execution, one per line."""
        states = runner.workflows.executions(execution.workflow_id).states(
            execution.execution_id
        )
        return "\n".join(
            states.get_output(state.id).output or ""
            for state in states.list(per_page=50)
            if state.status == WorkflowExecutionStatusEnum.FAILED
        )

    def delete_all(self) -> None:
        for utils, name in reversed(self._requested):
            for workflow in self._find(utils, name):
                _delete(
                    "workflow",
                    workflow.id,
                    lambda w=workflow: utils.delete_workflow(w),
                    lambda w=workflow: self._admin.delete_workflow(w),
                )

    @staticmethod
    def _find(utils: WorkflowUtils, name: str) -> list[Workflow]:
        try:
            return utils.find_workflows_by_name(name)
        except Exception as error:
            logger.warning(f"Failed to look up workflow {name}: {error}")
            return []
