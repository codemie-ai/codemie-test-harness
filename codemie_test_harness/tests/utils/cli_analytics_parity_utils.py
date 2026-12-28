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

from dataclasses import dataclass

import requests
from hamcrest import assert_that, equal_to

from codemie_test_harness.tests.test_data.cli_analytics_rollup_parity_test_data import (
    LIVE_REQUEST,
    ROLLUP_REQUEST,
)
from codemie_test_harness.tests.utils.cli_analytics_api_utils import CliAnalyticsApi

READ_ATTEMPTS = 4


@dataclass
class SessionTotals:
    """The totals of one window, read in the order rollup is bracketed by live reads."""

    period: str
    rollup_kpis: dict
    live_kpis: dict
    sessions_total_before: int
    sessions_total_after: int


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
    live = _read_data(api, "/overview", time_period=period, **LIVE_REQUEST)
    rollup = _read_data(api, "/overview", time_period=period, **ROLLUP_REQUEST)
    sessions_after = _read_data(
        api, "/sessions", time_period=period, page=0, per_page=1
    )["total"]
    return SessionTotals(
        period=period,
        rollup_kpis=rollup["kpis"],
        live_kpis=live["kpis"],
        sessions_total_before=sessions_before,
        sessions_total_after=sessions_after,
    )
