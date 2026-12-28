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

"""UI test of the "Me" checkbox of the Skills list filters."""

import re

import pytest
from hamcrest import assert_that, less_than_or_equal_to

from codemie_test_harness.tests.ui.pageobject.skills.skills_marketplace_page import (
    SkillsMarketplacePage,
)

SKILLS_LIST_REQUEST = re.compile(r"/v1/skills\?")
OBSERVATION_MS = 2000
# One request for the new filter; a few more are tolerated. The defect sends about 100 a second.
MAX_LIST_REQUESTS = 5


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="known bug: skills-created-by-me-filter-request-loop",
)
@pytest.mark.skill
@pytest.mark.ui
def test_created_by_me_filter_loads_the_skills_list_once(page):
    """Ticking "Me" loads the filtered list and then sends no further list requests."""
    marketplace = SkillsMarketplacePage(page)
    marketplace.navigate_to()
    page.wait_for_load_state("networkidle")
    requests = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.url)
            if SKILLS_LIST_REQUEST.search(request.url)
            else None
        ),
    )

    marketplace.created_by_me_checkbox.check()
    # A fixed window on purpose: the check is that requests stop, so there is nothing to wait for.
    page.wait_for_timeout(OBSERVATION_MS)
    sent = len(requests)
    page.goto("about:blank")  # ends the loop, or it keeps loading the server

    assert_that(
        sent,
        less_than_or_equal_to(MAX_LIST_REQUESTS),
        "The skills list is requested once for the filter, not in a loop",
    )
