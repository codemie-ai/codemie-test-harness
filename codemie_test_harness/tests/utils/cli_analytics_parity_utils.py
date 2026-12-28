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

"""Read the CLI Analytics Overview and Sessions totals of one window on both paths."""

import time
from dataclasses import dataclass

import requests
from hamcrest import assert_that, equal_to

from codemie_test_harness.tests.test_data.cli_analytics_rollup_parity_test_data import (
    LIVE_REQUEST,
    ROLLUP_EXCESS_POLL_SECONDS,
    ROLLUP_EXCESS_WAIT_SECONDS,
    ROLLUP_PARITY_KPIS,
    ROLLUP_REQUEST,
)
from codemie_test_harness.tests.utils.cli_analytics_api_utils import CliAnalyticsApi

READ_ATTEMPTS = 4


@dataclass
class SessionTotals:
    """One window read in the order sessions, live, rollup, live, sessions.

    The reads before and after the rollup read bracket it: a live value that moved
    in between means the baseline was not stable.
    """

    period: str
    rollup_kpis: dict
    live_kpis_before: dict
    live_kpis_after: dict
    sessions_total_before: int
    sessions_total_after: int

    def live_ceiling(self, kpi: str) -> int:
        """The highest live value seen while the rollup was read."""
        return max(self.live_kpis_before[kpi], self.live_kpis_after[kpi])

    def baseline_is_stable(self) -> bool:
        """The live paths agree with each other and did not move during the read."""
        return (
            self.sessions_total_before == self.sessions_total_after
            and self.sessions_total_before == self.live_kpis_before["total_sessions"]
            and all(
                self.live_kpis_before[kpi] == self.live_kpis_after[kpi]
                for kpi in ROLLUP_PARITY_KPIS
            )
        )

    def rollup_above_live(self) -> list:
        """The KPIs for which the rollup is above every live value read."""
        return [
            kpi
            for kpi in ROLLUP_PARITY_KPIS
            if self.rollup_kpis[kpi] > self.live_ceiling(kpi)
        ]


def _read_data(api: CliAnalyticsApi, path: str, **params) -> dict:
    """``data`` of a read endpoint. The stand closes an idle connection now and then, so
    a dropped connection is read again; any HTTP error status still fails at once."""
    for attempt in range(READ_ATTEMPTS):
        try:
            response = api.read(path, **params)
            break
        except requests.exceptions.ConnectionError:
            if attempt == READ_ATTEMPTS - 1:
                raise
    assert_that(response.status_code, equal_to(200), f"{path}: {response.text[:200]}")
    return response.json()["data"]


def read_session_totals(client, period: str) -> SessionTotals:
    api = CliAnalyticsApi(client)
    sessions_before = _read_data(
        api, "/sessions", time_period=period, page=0, per_page=1
    )["total"]
    live_before = _read_data(api, "/overview", time_period=period, **LIVE_REQUEST)
    rollup = _read_data(api, "/overview", time_period=period, **ROLLUP_REQUEST)
    live_after = _read_data(api, "/overview", time_period=period, **LIVE_REQUEST)
    sessions_after = _read_data(
        api, "/sessions", time_period=period, page=0, per_page=1
    )["total"]
    return SessionTotals(
        period=period,
        rollup_kpis=rollup["kpis"],
        live_kpis_before=live_before["kpis"],
        live_kpis_after=live_after["kpis"],
        sessions_total_before=sessions_before,
        sessions_total_after=sessions_after,
    )


def read_session_totals_until_settled(client, period: str) -> SessionTotals:
    """Read the window again until the baseline is stable and the rollup is not above
    live, or until the wait ends; return the last read.

    The rollup of a past day lags the live statements, so a rollup below live is
    normal and ends the wait at once. Only a rollup that stays above live is kept.
    """
    deadline = time.monotonic() + ROLLUP_EXCESS_WAIT_SECONDS
    while True:
        totals = read_session_totals(client, period)
        if totals.baseline_is_stable() and not totals.rollup_above_live():
            return totals
        if time.monotonic() + ROLLUP_EXCESS_POLL_SECONDS > deadline:
            return totals
        time.sleep(ROLLUP_EXCESS_POLL_SECONDS)
