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

"""Test data for the retry of a failed empty-answer turn."""

from dataclasses import dataclass

from codemie_test_harness.tests.utils.base_utils import get_random_name

# Default text the backend stores for an assistant turn that finished without an answer.
EMPTY_ANSWER_TEXT = (
    "The assistant finished without producing an answer. "
    "Please try again or rephrase your request."
)
ERROR_STATUS = "error"


@dataclass
class EmptyAnswerRetry:
    """The original question of a failed turn and the question sent to retry it."""

    original_question: str
    retry_question: str


def empty_answer_retry() -> EmptyAnswerRetry:
    suffix = get_random_name()
    return EmptyAnswerRetry(
        original_question=f"original question {suffix}",
        retry_question=f"retry question {suffix}",
    )
