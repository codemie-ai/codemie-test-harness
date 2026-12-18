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

"""Page object for the Budgets column of the Cost centers management list.

URL: /settings/administration/cost-centers

The list is a table with one row per cost center. The Budgets cell is the shared
BudgetSpendCell: a 'Total' line and a line per budget category (see
`ui/utils/budget_cell.py`), or the text '<N> project(s) without budget' for the projects
that have none, or '-' for a cost center without projects. The cells have no data-testid, so a
cell is found by the position of its column header.
"""

import re

from playwright.sync_api import expect
from reportportal_client import step

from codemie_test_harness.tests.ui.pageobject.administration.cost_centers_management_page import (
    CostCentersManagementPage,
)
from codemie_test_harness.tests.ui.utils.budget_cell import (
    BudgetLine,
    budget_cell_pattern,
)

COLUMN_HEADERS = [
    "Name",
    "Description",
    "Projects",
    "Budgets",
    "Created by",
    "Created at",
    "Actions",
]
USED_RE = re.compile(r"\bused\b", re.IGNORECASE)
# The bar a 'Used' column would draw. The page has no test ids; a progress bar is a
# progressbar role or an element with a progress class.
PROGRESS_BAR_SELECTOR = "[role='progressbar'], progress, [class*='progress']"
# The list request the page makes: the cost centers with their budget figures.
LIST_WITH_BUDGETS_URL = re.compile(
    r"/v1/admin/cost-centers\?(?:.*&)?include_budgets=true"
)


class CostCenterBudgetsListPage(CostCentersManagementPage):
    """Administration > Cost centers management: the Budgets column of each row."""

    # ── Locators ──────────────────────────────────────────────────────────────

    @property
    def column_headers(self):
        """The column headers of the cost centers table."""
        return self.page.locator("table thead th")

    def row(self, name: str):
        """The table row of a cost center."""
        return self._cost_center_row(name)

    def budgets_cell(self, name: str):
        """The 'Budgets' cell of a cost center's row, found by the position of its header."""
        return self.row(name).locator(
            "xpath=td[count(ancestor::table[1]/thead//th"
            "[normalize-space()='Budgets']/preceding-sibling::th) + 1]"
        )

    # ── Actions ───────────────────────────────────────────────────────────────

    @step
    def navigate_to_and_read_list(self) -> dict:
        """Open the list and return the body of the list request the page made for it."""
        with self.page.expect_response(
            lambda response: response.request.method == "GET"
            and LIST_WITH_BUDGETS_URL.search(response.url) is not None
        ) as response_info:
            self.navigate_to()
        assert response_info.value.status == 200, (
            f"The cost center list request answered {response_info.value.status}"
        )
        return response_info.value.json()

    @step
    def open_cost_center(self, name: str):
        """Click the name button of a cost center's row."""
        button = self.page.get_by_role("button", name=name, exact=True)
        expect(button).to_be_visible(timeout=15000)
        button.click()
        return self

    # ── Assertions ────────────────────────────────────────────────────────────

    @step
    def should_list_cost_center(self, name: str):
        """Verify the cost center has a row in the list."""
        expect(self.row(name)).to_be_visible(timeout=15000)
        return self

    @step
    def should_have_column_headers(self):
        """Verify the table has exactly the columns of the list, none called 'Used'."""
        expect(self.column_headers).to_have_text(COLUMN_HEADERS, timeout=15000)
        return self

    @step
    def should_show_no_used_column_or_bar_in_row(self, name: str):
        """Verify the row has no text 'Used' and no progress bar."""
        expect(self.row(name)).not_to_contain_text(USED_RE)
        expect(self.row(name).locator(PROGRESS_BAR_SELECTOR)).to_have_count(0)
        return self

    @step
    def should_show_budget_lines(self, name: str, lines: list[BudgetLine]):
        """Verify the row's Budgets cell holds exactly these lines, in this order."""
        expect(self.budgets_cell(name)).to_have_text(
            budget_cell_pattern(lines), timeout=15000
        )
        return self

    @step
    def should_show_budgets_text(self, name: str, text: str):
        """Verify the row's Budgets cell reads exactly this text."""
        expect(self.budgets_cell(name)).to_have_text(text, timeout=15000)
        return self

    @step
    def should_show_no_budget_lines(self, name: str):
        """Verify the row's Budgets cell shows no Total and no category label or line, and is not blank."""
        cell = self.budgets_cell(name)
        expect(cell).not_to_have_text(re.compile(r"^\s*$"), timeout=15000)
        for label in ("Total", "Platform", "CLI", "Premium models"):
            expect(cell).not_to_contain_text(label)
        expect(cell.locator("[data-tooltip-id='react-tooltip']")).to_have_count(0)
        return self
