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

"""UI tests: a failed assistant turn shows an error and a Retry button instead of a blank reply.

Covers:
  TC_008  A stored failed turn shows the backend error text and Retry, also after a reload
  TC_009  Retry sends the same message again and replaces the failed turn
  TC_010  The shared chat page shows the error and no Retry
  TC_012  An old turn stored as success with an empty answer shows the frontend's own
          error text and Retry

The failed turns are written to the conversation history through the API (no model call
produces them), then opened in the browser. Each test seeds and deletes its own conversation.
"""

import pytest
from hamcrest import assert_that, equal_to, has_length, is_not

from codemie_test_harness.tests.test_data.conversation_empty_answer_test_data import (
    EMPTY_ANSWER_TEXT,
    ERROR_STATUS,
)
from codemie_test_harness.tests.ui.pageobject.chats.chat_page import ChatPage


# @case empty-ai-replies-active-chat_TC_008
@pytest.mark.chat
@pytest.mark.conversations
@pytest.mark.ui
def test_failed_turn_shows_backend_error_and_retry_also_after_reload(
    page, failed_empty_answer_conversation
):
    """A stored failed turn shows the backend's error text and a Retry button in place of
    a blank reply, and shows the same after the page is reloaded."""
    _assistant, conversation_id, texts = failed_empty_answer_conversation
    chat_page = ChatPage(page)

    chat_page.open_conversation(conversation_id)
    chat_page.should_show_user_message_once(texts.original_question)
    chat_page.should_show_empty_answer_error()

    chat_page.refresh_page()

    chat_page.should_show_empty_answer_error()


# @case empty-ai-replies-active-chat_TC_009
@pytest.mark.chat
@pytest.mark.conversations
@pytest.mark.timeout(600)
@pytest.mark.ui
def test_retry_on_failed_turn_resends_message_and_replaces_failed_turn(
    page, failed_turn_after_success_conversation
):
    """Retry on a failed turn sends its question again: the error and Retry are gone, the
    question appears once, the chat answers with text that is not the error, and the
    earlier turn is unchanged."""
    _assistant, conversation_id, texts = failed_turn_after_success_conversation
    chat_page = ChatPage(page)

    chat_page.open_conversation(conversation_id)
    chat_page.should_show_empty_answer_error()
    chat_page.should_have_first_turn(texts.earlier_question, texts.earlier_answer)
    chat_page.should_show_user_message_once(texts.original_question)

    chat_page.click_retry()

    chat_page.should_have_replaced_failed_turn(assistant_messages=2)
    chat_page.should_not_have_retry_button()
    chat_page.should_have_message_counts(user_messages=2, assistant_messages=2)
    chat_page.should_show_user_message_once(texts.original_question)
    chat_page.should_have_first_turn(texts.earlier_question, texts.earlier_answer)


# @case empty-ai-replies-active-chat_TC_010
@pytest.mark.chat
@pytest.mark.conversations
@pytest.mark.ui
def test_shared_chat_shows_failed_turn_error_without_retry(
    failed_empty_answer_conversation, conversation_utils, reader_chat_page
):
    """A second user who opens the shared conversation sees the error text of the failed
    turn and no Retry button."""
    _assistant, conversation_id, _texts = failed_empty_answer_conversation
    share_token = conversation_utils.share_conversation(conversation_id).token

    reader_chat_page.navigate_to_shared_conversation(share_token)

    reader_chat_page.should_show_error_in_ai_message(EMPTY_ANSWER_TEXT)
    reader_chat_page.should_not_have_retry_button()


# @case empty-ai-replies-active-chat_TC_012
@pytest.mark.chat
@pytest.mark.conversations
@pytest.mark.ui
def test_turn_stored_as_success_with_empty_answer_shows_frontend_error_and_retry(
    page, empty_message_conversation, conversation_utils
):
    """An old turn stored as a success whose answer is an empty string shows the
    frontend's own error text and a Retry button instead of a blank reply."""
    _assistant, conversation_id, texts = empty_message_conversation
    chat_page = ChatPage(page)

    # Precondition: the stored Assistant item has an empty message and no error status
    stored = conversation_utils.get_conversation_by_id(conversation_id).history
    stored_assistant = [item for item in stored if item.role == "Assistant"]
    assert_that(stored_assistant, has_length(1))
    assert_that(stored_assistant[0].message, equal_to(""))
    assert_that(stored_assistant[0].status, is_not(equal_to(ERROR_STATUS)))

    chat_page.open_conversation(conversation_id)

    chat_page.should_show_user_message_once(texts.original_question)
    chat_page.should_show_frontend_error()
