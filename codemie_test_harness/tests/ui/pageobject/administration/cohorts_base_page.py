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

"""What the Cohorts pages share: the paged table, its search and filters, and rewritten answers.

Every table request is awaited by its own query, so a check that reads all rows never sees
the rows of the previous query. Rewritten answers live in this browser page only; nothing
changes on the platform.
"""

import re
from collections import defaultdict
from contextlib import contextmanager
from urllib.parse import parse_qs, quote, urlparse

from playwright.sync_api import Locator, expect
from reportportal_client import step

from codemie_test_harness.tests.ui.pageobject.base_page import BasePage
from codemie_test_harness.tests.ui.pageobject.components.toast import VARIANT_CLASSES
from codemie_test_harness.tests.ui.test_data.cohorts_ui_test_data import (
    DEFAULT_PAGE_SIZE,
    ErrorAnswer,
)

COHORTS_PATH = "/settings/administration/cohorts"

COHORTS_REQUEST = re.compile(r"/v1/admin/cohorts(\?|$)")
USERS_REQUEST = re.compile(r"/v1/admin/enrichment-users(\?|$)")

LOAD_TIMEOUT_MS = 15000


def is_cohort_write(request, method: str) -> bool:
    """Whether the request changes cohorts with this method."""
    return request.method == method and "/v1/admin/cohorts" in request.url


def cohort_address(cohort_id: str, suffix: str = "") -> str:
    """Page address of a cohort; ``suffix`` is '/edit', '/members' or '/models'."""
    return f"{COHORTS_PATH}/{quote(cohort_id, safe='')}{suffix}"


def cohort_request(cohort_id: str, suffix: str = "") -> re.Pattern:
    """API request of a cohort; ``suffix`` is '/members' or '/models'."""
    path = f"/v1/admin/cohorts/{quote(cohort_id, safe='')}{suffix}"
    return re.compile(rf"{re.escape(path)}(\?|$)")


class CohortsBasePage(BasePage):
    """Base of the cohort list, form and details pages."""

    # Set by a subclass: the request that fills its table, and the table's columns in order.
    TABLE_REQUEST: re.Pattern
    COLUMNS: tuple[str, ...]

    def __init__(self, page):
        super().__init__(page)
        self._chosen = defaultdict(set)

    # ── Locators ──────────────────────────────────────────────────────────────

    @property
    def content(self) -> Locator:
        """The page beside the Settings sidebar."""
        return self.page.get_by_role("main")

    @property
    def loading(self) -> Locator:
        """'Loading' spinner of the page or of the table."""
        return self.content.get_by_role("status", name="Loading", exact=True)

    @property
    def rows(self) -> Locator:
        """Body rows of the table; an empty table has one row with the empty text."""
        return self.content.locator("tbody").get_by_role("row")

    @property
    def search_input(self) -> Locator:
        """'Search' box above the table."""
        return self.content.get_by_role("textbox", name="Search", exact=True)

    @property
    def clear_all_button(self) -> Locator:
        """'Clear All', shown only while a filter is set."""
        return self.content.get_by_role("button", name="Clear All", exact=True)

    @property
    def not_found_heading(self) -> Locator:
        """Heading of the not-found page."""
        return self.page.get_by_role("heading", name="Page Not Found", exact=True)

    def heading(self, title: str) -> Locator:
        """Title of the page."""
        return self.content.get_by_role("heading", name=title, exact=True, level=1)

    def cell(self, row: Locator, column: str) -> Locator:
        """Cell of the row in the named column."""
        return row.get_by_role("cell").nth(self.COLUMNS.index(column))

    def filter_select(self, label: str) -> Locator:
        """Filter with this label; its own text is the chosen values or the placeholder."""
        return self.content.locator(f'div.p-multiselect[aria-label="{label}"]')

    @property
    def page_size_options(self) -> Locator:
        """Sizes in the open page size list, without the control's own hidden copies."""
        return self.page.get_by_role(
            "listbox", name="Items per page", exact=True
        ).get_by_role("option")

    def dialog(self, title: str) -> Locator:
        """Dialog with this title."""
        return self.page.get_by_role("dialog", name=title, exact=True)

    def load_error(self, title: str) -> Locator:
        """Load error banner with this title."""
        return self.content.get_by_role("alert").filter(has_text=title)

    # ── Waiting for the table ─────────────────────────────────────────────────

    @contextmanager
    def _table_reloaded(self, **query):
        """Wait until the table shows the answer to a request with exactly these values.

        A parameter given as an empty list must be absent from the request.
        """
        expected = {
            name: sorted(map(str, value if isinstance(value, list) else [value]))
            for name, value in query.items()
        }

        def answers(response) -> bool:
            if response.request.method != "GET":
                return False
            if not self.TABLE_REQUEST.search(response.url):
                return False
            sent = parse_qs(urlparse(response.url).query)
            return all(
                sorted(sent.get(name, [])) == values
                for name, values in expected.items()
            )

        with self.page.expect_response(answers) as response:
            yield response
        expect(self.loading).to_have_count(0, timeout=LOAD_TIMEOUT_MS)

    # ── Actions ───────────────────────────────────────────────────────────────

    @step
    def open_address(self, address: str):
        """Open a page by its address."""
        self.page.goto(address)
        return self

    @step
    def search(self, text: str):
        """Search the table; an empty text removes the search."""
        with self._table_reloaded(q=text or []):
            self.search_input.fill(text)
        return self

    def _query_values(self, label: str) -> dict[str, list[str]]:
        return {label.lower().replace(" ", "_"): sorted(self._chosen[label])}

    @step
    def toggle_filter(self, label: str, *values: str):
        """Find each value with the filter's own search box and click it."""
        self._chosen[label] ^= set(values)
        value_search = self.page.get_by_placeholder(
            f"Search {label.lower()}", exact=True
        )
        with self._table_reloaded(**self._query_values(label)):
            self.filter_select(label).click()
            for value in values:
                value_search.fill(value)
                self.page.get_by_role("option", name=value, exact=True).click()
        value_search.press("Escape")
        expect(value_search).to_be_hidden()
        return self

    @step
    def clear_filters(self) -> int:
        """Press Clear All and return the total of the unfiltered answer."""
        cleared = {
            name: [] for label in self._chosen for name in self._query_values(label)
        }
        self._chosen.clear()
        with self._table_reloaded(**cleared) as response:
            self.clear_all_button.click()
        return response.value.json()["total"]

    @step
    def open_table_page(self, number: int):
        """Open a page of the table."""
        with self._table_reloaded(page=number - 1):
            self.pagination_page_button(number).click()
        return self

    @step
    def choose_page_size(self, size: int):
        """Choose the rows per page; the page size list must be open."""
        with self._table_reloaded(per_page=size):
            self.page.get_by_role("option", name=f"{size} items", exact=True).click()
        return self

    @step
    def retry_loading(self, title: str):
        """Press Retry in the load error banner."""
        self.load_error(title).get_by_role("button", name="Retry", exact=True).click()
        return self

    # ── Rewritten answers ─────────────────────────────────────────────────────

    def _answer(self, request: re.Pattern, method: str, handler):
        """Give the requests of one method to ``handler``; the others go on."""

        def handle(route):
            if route.request.method != method:
                route.fallback()
                return
            handler(route)

        self.page.route(request, handle)
        return self

    @step
    def serve_error(self, request: re.Pattern, error: ErrorAnswer, method="GET"):
        """Answer the request with an error, without sending it to the platform."""
        return self._answer(
            request,
            method,
            lambda route: route.fulfill(status=error.status, json=error.body),
        )

    @step
    def let_through(self, request: re.Pattern):
        """Stop answering the request in the browser."""
        self.page.unroute(request)
        return self

    # ── Assertions ────────────────────────────────────────────────────────────

    @step
    def should_be_titled(self, title: str):
        """The page with this title is open."""
        expect(self.heading(title)).to_be_visible(timeout=LOAD_TIMEOUT_MS)
        return self

    @step
    def should_be_on_the_list(self):
        """The cohort list is open, not a cohort's own page."""
        expect(self.page).to_have_url(re.compile(rf"{COHORTS_PATH}/?(\?.*)?$"))
        return self.should_be_titled("Cohorts management")

    @step
    def should_show_not_found_without(self, text: str):
        """The not-found page is shown, and nothing on it has the text."""
        expect(self.not_found_heading).to_be_visible(timeout=LOAD_TIMEOUT_MS)
        expect(self.page.get_by_text(text)).to_have_count(0)
        return self

    @step
    def should_show_text(self, text: str):
        """The page shows an element with exactly this text."""
        expect(self.content.get_by_text(text, exact=True)).to_be_visible(
            timeout=LOAD_TIMEOUT_MS
        )
        return self

    @step
    def should_show_load_error(self, title: str, error: ErrorAnswer):
        """The banner shows the title, the reason and Retry."""
        banner = self.load_error(title)
        expect(banner).to_contain_text(error.shown_as, timeout=LOAD_TIMEOUT_MS)
        expect(banner.get_by_role("button", name="Retry", exact=True)).to_be_visible()
        return self

    @step
    def should_show_no_load_error(self, title: str):
        """The banner is gone."""
        expect(self.load_error(title)).to_have_count(0, timeout=LOAD_TIMEOUT_MS)
        return self

    @step
    def should_list_only(self, column: str, values: list[str]):
        """Every row has one of the values in the column."""
        one_of = re.compile(rf"^({'|'.join(map(re.escape, values))})$")
        expect(self.cell(self.rows.first, column)).to_have_text(one_of)
        for row in self.rows.all():
            expect(self.cell(row, column)).to_have_text(one_of)
        return self

    @step
    def should_show_total(self, total: int):
        """The table reports the total; a single page has no pager, so its rows are counted."""
        if total > DEFAULT_PAGE_SIZE:
            expect(
                self.content.get_by_text(f"of {total} items", exact=True)
            ).to_be_visible()
        else:
            expect(self.rows).to_have_count(total)
        return self

    @step
    def should_have_empty_filters(self, *labels: str):
        """The filters show their placeholders, and Clear All is not offered."""
        for label in labels:
            expect(self.filter_select(label)).to_contain_text(f"Select {label.lower()}")
        expect(self.clear_all_button).to_have_count(0)
        return self

    @step
    def should_offer_page_sizes(self, sizes: list[str]):
        """Open the page size list: it offers exactly these sizes."""
        self.show_per_page_dropdown.click()
        expect(self.page_size_options).to_have_text(sizes)
        return self

    @step
    def should_announce(self, text: str, variant: str, timeout=60000):
        """A toast of the variant shows the text; the default wait covers a cohort being built,
        which the page polls every 5 seconds."""
        expect(
            self.page.locator(f".{VARIANT_CLASSES[variant]}").filter(has_text=text)
        ).to_be_visible(timeout=timeout)
        return self
