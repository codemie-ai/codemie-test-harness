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

"""Test data for the LLM Model Distribution check (/v1/analytics/llms-usage)."""

# The window ends this long ago, so the usage documents of runs inside it are all indexed.
SETTLED_WINDOW_LAG_HOURS = 1
# Length of the window: long enough that a stand in use has workflow runs inside it.
SETTLED_WINDOW_DAYS = 2

# The row endpoints (workflows-executions, assistants-requests) page through at most the
# first 10,000 rows of a range (ten pages of the largest page size, MAX_PER_PAGE).
ROW_PAGES_CAP = 10
