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

"""The Budgets cell of the Projects management list, read as the cost center pages show it.

Extends `ProjectManagementPage` without changing it. Projects management and the cost center
pages render the cell with the same component (BudgetSpendCell), so a test can compare them.
"""

import re

from playwright.sync_api import expect
from reportportal_client import step

from codemie_test_harness.tests.ui.pageobject.administration.project_management_page import (
    ProjectManagementPage,
)
from codemie_test_harness.tests.ui.utils.budget_cell import (
    BudgetLine,
    budget_cell_pattern,
)


class ProjectManagementBudgetsPage(ProjectManagementPage):
    """Administration > Projects management: the Budgets cell of a project's row."""

    @step
    def should_show_budget_lines(self, project_name: str, lines: list[BudgetLine]):
        """Verify a project's Budgets cell holds exactly these lines, in this order."""
        expect(self._budgets_cell(project_name)).to_have_text(
            budget_cell_pattern(lines), timeout=15000
        )
        return self

    @step
    def should_show_no_budgets_column_or_filter(self):
        """Verify the projects table has no 'Budgets' column and the list has no Budgets
        filter (what the page shows while budget management is off)."""
        expect(self.project_table.locator("thead th").first).to_be_visible(
            timeout=15000
        )
        expect(
            self.project_table.locator("thead th").filter(
                has_text=re.compile(r"^\s*Budgets\s*$")
            )
        ).to_have_count(0)
        expect(self.page.locator("#budget-assignment-filter")).to_have_count(0)
        return self
