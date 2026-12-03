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

"""Test data for a failed or empty assistant turn: its texts and the stored history that seeds it."""

from dataclasses import dataclass
from datetime import datetime

from codemie_sdk.models.conversation import HistoryItem

from codemie_test_harness.tests.utils.base_utils import get_random_name

# Default text the backend stores for an assistant turn that finished without an answer.
EMPTY_ANSWER_TEXT = (
    "The assistant finished without producing an answer. "
    "Please try again or rephrase your request."
)
# Text the frontend shows for a stored turn with an empty answer and no stored error status.
FRONTEND_ERROR_TEXT = "Oops! Something went wrong"
ERROR_STATUS = "error"
RETRY_BUTTON_NAME = "Retry"


@dataclass
class EmptyAnswerRetry:
    """The texts of a failed turn: its question, the question sent to retry it through the
    API, and an earlier successful turn that some seeds hold before it."""

    original_question: str
    retry_question: str
    earlier_question: str
    earlier_answer: str


def empty_answer_retry() -> EmptyAnswerRetry:
    suffix = get_random_name()
    return EmptyAnswerRetry(
        original_question=f"original question {suffix}",
        retry_question=f"retry question {suffix}",
        earlier_question=f"earlier question {suffix}",
        earlier_answer=f"earlier answer {suffix}",
    )


def _item(
    role: str, message: str, history_index: int, status: str | None = None
) -> HistoryItem:
    return HistoryItem(
        role=role,
        message=message,
        historyIndex=history_index,
        date=datetime.now(),
        fileNames=[],
        status=status,
    )


def failed_turn_history(texts: EmptyAnswerRetry) -> list[HistoryItem]:
    """One turn at index 0: the question and the empty-answer text with status ``error``."""
    return [
        _item("User", texts.original_question, 0),
        _item("Assistant", EMPTY_ANSWER_TEXT, 0, ERROR_STATUS),
    ]


def failed_turn_after_success_history(texts: EmptyAnswerRetry) -> list[HistoryItem]:
    """A successful turn at index 0, then the failed turn at index 1."""
    return [
        _item("User", texts.earlier_question, 0),
        _item("Assistant", texts.earlier_answer, 0),
        _item("User", texts.original_question, 1),
        _item("Assistant", EMPTY_ANSWER_TEXT, 1, ERROR_STATUS),
    ]


def empty_message_history(texts: EmptyAnswerRetry) -> list[HistoryItem]:
    """One turn at index 0 saved as a success whose Assistant message is an empty string,
    with no stored status (a turn saved before the backend recorded failures)."""
    return [
        _item("User", texts.original_question, 0),
        _item("Assistant", "", 0),
    ]
