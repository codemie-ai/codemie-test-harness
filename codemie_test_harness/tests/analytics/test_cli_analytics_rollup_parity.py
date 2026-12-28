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

"""CLI Analytics: the rollup-served Overview counts the sessions the live statements count.

For the same window and no filter, the Overview served by the per-user start-day rollup
(the UI's own request) must report the session counts of the live Overview and of the
Sessions list.
"""

import pytest
from hamcrest import assert_that, equal_to

from codemie_test_harness.tests.test_data.cli_analytics_rollup_parity_test_data import (
    ROLLUP_PARITY_KPIS,
    ROLLUP_PARITY_PERIODS,
)
from codemie_test_harness.tests.utils.cli_analytics_parity_utils import (
    SessionTotals,
    read_session_totals,
)


@pytest.fixture(scope="module", params=ROLLUP_PARITY_PERIODS)
def session_totals(request, analytics_utils, cli_analytics_enabled) -> SessionTotals:
    """The totals of one window on both paths: a read-only snapshot, nothing is created."""
    return read_session_totals(analytics_utils.client, request.param)


# @case cli_analytics_rollup_live_session_parity_TC_001
@pytest.mark.parametrize("kpi", ROLLUP_PARITY_KPIS)
@pytest.mark.cli_analytics
@pytest.mark.api
def test_rollup_overview_counts_same_sessions_as_live(session_totals, kpi):
    """The rollup Overview reports the live Overview's session KPI for the same window."""
    live = session_totals.live_kpis
    assert_that(  # repro:precondition
        session_totals.sessions_total_before,
        equal_to(live["total_sessions"]),
        "the live Overview and the Sessions list disagree: no stable live baseline",
    )
    assert_that(  # repro:precondition
        session_totals.sessions_total_after,
        equal_to(session_totals.sessions_total_before),
        "sessions arrived while the totals were read: no stable live baseline",
    )

    assert_that(  # repro:symptom
        session_totals.rollup_kpis[kpi],
        equal_to(live[kpi]),
        f"rollup {kpi} differs from live for {session_totals.period}",
    )
