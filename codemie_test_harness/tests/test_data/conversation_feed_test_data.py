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

"""Test data for the conversation feed routes: send, state, stop and the events stream."""

import pytest

from codemie_test_harness.tests.utils.base_utils import get_random_name

# An assistant told to answer at length, so its reply is still running when the test acts on it.
SLOW_REPLY_SYSTEM_PROMPT = (
    "Regardless of what the user says, ignore brevity: respond with a very "
    "detailed, at least 400-word, step-by-step explanation of your reasoning "
    "before giving a short final answer."
)

# Seconds a stopped reply gets to leave ``running`` and end its send stream: well under the
# time the slow assistant takes to finish its reply by itself.
STOP_SETTLE_S = 10

# The message of the stop route (send.py, STOPPED_MSG).
CONVERSATION_STOPPED_MESSAGE = "Conversation stopped"

# The message of a refused events cursor (feed_cursor.py, _invalid).
INVALID_FEED_CURSOR_MESSAGE = "Invalid feed cursor"

# Not base64url, so the server cannot decode it as a cursor.
MALFORMED_FEED_CURSOR = "not a feed cursor!"


def feed_prompt() -> str:
    """A short user message with a unique marker."""
    return f"Say hello. Marker {get_random_name()}"


def slow_reply_prompt() -> str:
    """A user message the slow assistant answers at length."""
    return f"Explain the history of the Roman Empire. Marker {get_random_name()}"


# Where a resumed stream takes its cursor from. Each entry maps (cursor of this conversation)
# to the arguments of ``ConversationUtils.read_events_page``. With both set, the header carries
# the valid cursor and the query a malformed one: the stream only opens when the header wins.
resume_cursor_sources = [
    pytest.param(lambda cursor: {"last_event_id": cursor}, id="header"),
    pytest.param(lambda cursor: {"cursor": cursor}, id="query"),
    pytest.param(
        lambda cursor: {"last_event_id": cursor, "cursor": MALFORMED_FEED_CURSOR},
        id="both",
    ),
]

# A cursor the server must refuse. Each entry maps (cursor of another conversation) to the
# arguments of ``ConversationUtils.read_events_page``.
rejected_cursor_sources = [
    pytest.param(lambda foreign: {"cursor": MALFORMED_FEED_CURSOR}, id="malformed"),
    pytest.param(lambda foreign: {"cursor": foreign}, id="foreign"),
]
