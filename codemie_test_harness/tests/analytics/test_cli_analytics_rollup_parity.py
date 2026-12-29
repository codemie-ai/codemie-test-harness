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

"""CLI Analytics: the Overview that can be served by the rollup does not count more
sessions than the live statements.

For the same window and no filter, the Overview requested with the class lists and the
buckets off (the UI's request) is compared with the live Overview. The backend *tries*
the rollup for that request and answers from live data when the rollup is off,
incomplete or stale, and the response does not say which path answered. A green run
therefore does not prove the rollup was read; it only checks that total_sessions is
above 0 and that no rollup is above live.

The check is one-sided on purpose. The rollup of a past day lags the live statements
by about 20 minutes, so a rollup below live is normal and the test accepts it. It fails
only when the rollup stays above live while the read is repeated. It therefore does not
catch a rollup that is missing sessions. A session active only before its start day is
counted live but cannot be in the rollup, so exact equality is not guaranteed either.
"""

import pytest
from hamcrest import assert_that, equal_to, greater_than, less_than_or_equal_to

from codemie_test_harness.tests.test_data.cli_analytics_rollup_parity_test_data import (
    ROLLUP_PARITY_KPIS,
    ROLLUP_PARITY_PERIODS,
)
from codemie_test_harness.tests.utils.cli_analytics_parity_utils import (
    SessionTotals,
    read_session_totals_until_settled,
)


@pytest.fixture(params=ROLLUP_PARITY_PERIODS)
def session_totals(request, analytics_utils, cli_analytics_enabled) -> SessionTotals:
    """The totals of one window on both paths: a read-only snapshot, nothing is created.

    Function scoped, so a rerun reads the stand again instead of the same stale numbers.
    """
    return read_session_totals_until_settled(analytics_utils.client, request.param)


# @case cli_analytics_rollup_live_session_parity_TC_001
@pytest.mark.cli_analytics
@pytest.mark.api
def test_rollup_overview_does_not_count_more_sessions_than_live(session_totals):
    """The Overview that can be served by the rollup is not above the live Overview."""
    assert_that(  # repro:precondition
        session_totals.baseline_is_stable(),
        equal_to(True),
        f"no stable live baseline for {session_totals.period}: the live Overview, "
        f"the Sessions list or a live KPI moved while the totals were read",
    )
    assert_that(
        session_totals.live_kpis_before["total_sessions"],
        greater_than(0),
        f"no sessions in {session_totals.period}: nothing to compare",
    )

    for kpi in ROLLUP_PARITY_KPIS:
        assert_that(  # repro:symptom
            session_totals.rollup_kpis[kpi],
            less_than_or_equal_to(session_totals.live_ceiling(kpi)),
            f"rollup {kpi} stays above live for {session_totals.period}",
        )
