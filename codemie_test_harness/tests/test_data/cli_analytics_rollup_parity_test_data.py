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

# Windows that start at midnight and fit the default raw-data retention (90 days), so the
# backend does not cut them back. ``last_year`` is cut to the retention period and can be
# answered from live data on a stand that keeps raw data longer than the rollup covers.
ROLLUP_PARITY_PERIODS = ["last_30_days", "last_60_days"]

# Overview KPIs that count sessions.
ROLLUP_PARITY_KPIS = ["total_sessions", "dead_sessions"]

# The UI's Overview request, with the class lists and the buckets off: with both off the
# backend tries the rollup and falls back to the live statements when the rollup is off,
# incomplete or stale. The response does not say which one answered. Asking for the class
# lists and the buckets always takes the live statements.
ROLLUP_REQUEST = {
    "include_class_lists": "false",
    "include_buckets": "false",
    "include_total_users": "true",
}
LIVE_REQUEST = {
    "include_class_lists": "true",
    "include_buckets": "true",
    "include_total_users": "true",
}

# The rollup of a past day can lag the live statements by about 20 minutes, so a rollup
# below live is normal. A rollup above live is the defect; it is read again for this long
# before it counts as one.
ROLLUP_EXCESS_WAIT_SECONDS = 150
ROLLUP_EXCESS_POLL_SECONDS = 30
