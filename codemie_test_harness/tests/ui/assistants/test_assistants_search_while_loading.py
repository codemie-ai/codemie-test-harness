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

"""UI test of the Assistants list search while the page is still loading its filters."""

import re

import pytest
from playwright.sync_api import expect

from codemie_test_harness.tests.ui.pageobject.administration.category_filtered_list_page import (
    CategoryFilteredListPage,
)

SEARCH_TERM = "zz-autotest-nomatch-7f3a"
CREATED_BY_OPTIONS = re.compile(r"/v1/assistants/users(\?|$)")


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="known bug: assistants-search-text-lost-while-filters-load",
)
@pytest.mark.assistant
@pytest.mark.ui
def test_assistants_search_text_survives_filter_loading(page):
    """Text typed into Search stays there and is applied when the "Created by" options, which
    the page loads in the background, arrive right after the typing."""
    held = []

    def hold(route):
        held.append((route, route.fetch()))

    page.route(CREATED_BY_OPTIONS, hold)
    assistants = CategoryFilteredListPage(page)
    with page.expect_request(CREATED_BY_OPTIONS):
        page.goto("/assistants/project", wait_until="domcontentloaded")
    expect(assistants.search_input).to_be_visible()
    # The answer must be ready: it has to arrive before the search applies itself (1 s).
    while not held:
        page.wait_for_timeout(200)

    assistants.search_input.fill(SEARCH_TERM)
    for route, response in held:
        route.fulfill(response=response)

    assistants.should_have_query_param("search", SEARCH_TERM)
    assistants.should_show_search_value(SEARCH_TERM)
