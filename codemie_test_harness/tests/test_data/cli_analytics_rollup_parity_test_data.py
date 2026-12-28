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

"""Test data for the CLI Analytics rollup and live session-count parity."""

# Windows long enough to span the days the per-user start-day rollup keeps current.
ROLLUP_PARITY_PERIODS = ["last_year", "last_30_days"]

# Overview KPIs that count sessions: the rollup must give the live statements' number.
ROLLUP_PARITY_KPIS = ["total_sessions", "dead_sessions"]

# The UI's own Overview request is served by the rollup; asking for the class lists and
# the buckets makes the same request take the live statements.
ROLLUP_REQUEST = {"include_class_lists": "false", "include_buckets": "false"}
LIVE_REQUEST = {"include_class_lists": "true", "include_buckets": "true"}
