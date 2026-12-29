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

"""Workflow chat like/dislike feedback state persists across page reloads."""

import logging

import pytest
from codemie_sdk.models.workflow import WorkflowMode

from codemie_test_harness.tests.ui.pageobject.chats.chat_page import ChatPage
from codemie_test_harness.tests.ui.pageobject.workflows import WorkflowDetailsPage
from codemie_test_harness.tests.ui.test_data.chat_test_data import (
    get_simple_test_message,
)
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.yaml_utils import prepare_yaml_content

logger = logging.getLogger(__name__)

ACK_NODE_ID = "test_request_ack"


@pytest.fixture
def transform_workflow(workflow_utils):
    """Workflow that answers through a transform node: no LLM call and no summarization."""
    yaml_content = prepare_yaml_content(
        {
            "enable_summarization_node": False,
            "custom_nodes": [
                {
                    "id": ACK_NODE_ID,
                    "custom_node_id": "transform_node",
                    "config": {
                        "input_source": "state_schema",
                        "mappings": [
                            {
                                "output_field": "output",
                                "type": "template",
                                "template": "Test request accepted: {{ user_input }}",
                            }
                        ],
                    },
                }
            ],
            "states": [
                {
                    "id": ACK_NODE_ID,
                    "custom_node_id": ACK_NODE_ID,
                    "next": {"state_id": "end"},
                }
            ],
        }
    )
    created_workflow = workflow_utils.create_workflow(
        workflow_name=get_random_name(),
        workflow_type=WorkflowMode.SEQUENTIAL,
        shared=True,
        workflow_yaml=yaml_content,
    )
    workflow = workflow_utils.get_workflow(created_workflow.id)
    yield workflow
    try:
        workflow_utils.delete_workflow(workflow)
    except Exception as e:
        logger.warning(f"Failed to delete workflow {workflow.id}: {e}")


@pytest.mark.workflow
@pytest.mark.ui
@pytest.mark.prod_regression
def test_workflow_chat_like_dislike_feedback_state_visible_and_persists_after_reload(
    page, transform_workflow
):
    """Like/dislike state in workflow chat survives reload and stays cleared after removal."""
    details_page = WorkflowDetailsPage(page)
    details_page.navigate_to(transform_workflow.id)
    details_page.click_run_chat()

    chat_page = ChatPage(page)
    test_message = get_simple_test_message()
    chat_page.send_message(test_message.content)
    chat_page.wait_for_assistant_response()
    page.wait_for_timeout(500)  # let the post-run history refresh finish before liking

    chat_page.should_have_like_button_inactive()
    chat_page.click_assistant_message_like()
    chat_page.should_have_like_button_active()

    chat_page.refresh_page()
    chat_page.should_have_history_visible()

    chat_page.should_have_like_button_active()

    chat_page.click_assistant_message_remove_like()
    chat_page.should_have_delete_feedback_dialog_visible()
    chat_page.confirm_delete_feedback()
    chat_page.should_have_like_button_inactive()

    chat_page.refresh_page()
    chat_page.should_have_history_visible()
    chat_page.should_have_like_button_inactive()

    chat_page.should_have_dislike_button_inactive()
    chat_page.click_assistant_message_dislike()
    chat_page.should_have_submit_feedback_dialog_visible()
    chat_page.select_feedback_option("Other")
    chat_page.send_feedback()
    chat_page.should_have_dislike_button_active()

    chat_page.refresh_page()
    chat_page.should_have_history_visible()

    chat_page.should_have_dislike_button_active()

    chat_page.click_assistant_message_remove_dislike()
    chat_page.should_have_delete_feedback_dialog_visible()
    chat_page.confirm_delete_feedback()
    chat_page.should_have_dislike_button_inactive()

    chat_page.refresh_page()
    chat_page.should_have_history_visible()
    chat_page.should_have_dislike_button_inactive()
