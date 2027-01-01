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

"""Picks Enrichment values and predefined cohorts of the stand for the Cohorts UI tests.

Users created by tests have no Enrichment data, so the totals behind a country stay the same
while other tests run.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Optional

from codemie_sdk.models.cohort import Cohort, CohortType
from hamcrest import assert_that, is_, not_none

from codemie_test_harness.tests.utils.cohort_utils import (
    COHORT_PAGE_SIZE,
    MIXED,
    CohortUtils,
)

# Rows a filtered cohort list may have, so all of them are on its first page (20 rows) even
# when other tests add a few cohorts.
FEW_ROWS = 12


@dataclass(frozen=True)
class UserFilterSample:
    """Values for the user table, and how many users the API finds for them."""

    countries: list[str]
    job_title: str
    country_total: int
    country_and_job_title_total: int


@dataclass(frozen=True)
class CohortListSample:
    """Predefined cohorts of two countries, and one cohort that also has a job title."""

    country: Cohort
    other_country: Cohort
    with_job_title: Cohort

    @property
    def countries(self) -> list[str]:
        return [self.country.name, self.other_country.name]

    @property
    def job_title(self) -> str:
        return self.with_job_title.attributes["job_title"]


def _user_total(cohort_utils: CohortUtils, **filters: list[str]) -> int:
    return cohort_utils.client.cohorts.list_users(per_page=1, **filters).total


def _found(value, needed: str):
    assert_that(value, is_(not_none()), f"the stand needs {needed}")
    return value


def pick_country(
    cohort_utils: CohortUtils, at_least: int, at_most: Optional[int] = None
) -> str:
    """The first country held by a number of platform users inside the bounds."""
    countries = cohort_utils.client.cohorts.list_values("country").values
    country = next(
        (
            country
            for country in countries
            if at_least
            <= _user_total(cohort_utils, country=[country])
            <= (at_most or float("inf"))
        ),
        None,
    )
    return _found(country, f"a country of {at_least} to {at_most or 'any'} users")


def pick_user_filter_sample(
    cohort_utils: CohortUtils, country: str
) -> UserFilterSample:
    """``country``, another one, and a job title somebody in ``country`` has."""
    listed = cohort_utils.client.cohorts.list_users(
        country=[country], per_page=COHORT_PAGE_SIZE
    ).items
    job_title = _found(
        next((user.job_title for user in listed if user.job_title), None),
        f"a user of {country} with a job title",
    )
    other = _found(
        next(
            (
                value
                for value in cohort_utils.client.cohorts.list_values("country").values
                if value != country and _user_total(cohort_utils, country=[value])
            ),
            None,
        ),
        "users of two countries",
    )
    countries = [country, other]
    return UserFilterSample(
        countries=countries,
        job_title=job_title,
        country_total=_user_total(cohort_utils, country=countries),
        country_and_job_title_total=_user_total(
            cohort_utils, country=countries, job_title=[job_title]
        ),
    )


def pick_cohort_list_sample(cohort_utils: CohortUtils) -> CohortListSample:
    """Cohorts whose filters and names find few rows, so a check reads one page.

    A country cohort is named after its country. ``with_job_title`` is a cohort whose members
    all share the first country and one job title.
    """
    predefined = cohort_utils.list_all(type=CohortType.PREDEFINED.value)
    names = [cohort.name.lower() for cohort in predefined]
    rows = Counter(cohort.attributes.get("country") for cohort in predefined)
    country_cohorts = {
        cohort.name: cohort
        for cohort in predefined
        if cohort.attributes.get("country") == cohort.name
        and rows[cohort.name] <= FEW_ROWS // 2
        and sum(cohort.name.lower() in name for name in names) <= FEW_ROWS
    }
    with_job_title = _found(
        next(
            (
                cohort
                for cohort in predefined
                if cohort.attributes.get("country") in country_cohorts
                and cohort.attributes.get("job_title") not in (None, "", MIXED)
            ),
            None,
        ),
        "a predefined cohort of one country and one job title",
    )
    country = country_cohorts.pop(with_job_title.attributes["country"])
    other_country = _found(
        next(iter(country_cohorts.values()), None), "a second country with few cohorts"
    )
    return CohortListSample(country, other_country, with_job_title)
