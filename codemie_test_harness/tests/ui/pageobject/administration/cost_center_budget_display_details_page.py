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

"""The Cost Center Details page with the checks of the budget display.

Extends `CostCenterDetailsPage` without changing it: the linked projects section is the one
with the row actions, and the rollup card can be checked for a 'Used' label or bar.
"""

import re

from playwright.sync_api import expect
from reportportal_client import step

from codemie_test_harness.tests.ui.pageobject.administration.cost_center_budgets_list_page import (
    PROGRESS_BAR_SELECTOR,
)
from codemie_test_harness.tests.ui.pageobject.administration.cost_center_details_page import (
    CostCenterDetailsPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.cost_center_project_actions_section import (
    CostCenterProjectActionsSection,
)
from codemie_test_harness.tests.ui.utils.money import format_money

# A label that is only 'Used'. The card's '% used' label is accepted and does not match.
USED_LABEL_RE = re.compile(r"^\s*used\s*$", re.IGNORECASE)


class CostCenterBudgetDisplayDetailsPage(CostCenterDetailsPage):
    """Administration > Cost Center Detail page, budget display checks."""

    @property
    def linked_projects(self) -> CostCenterProjectActionsSection:
        """The 'Linked projects' section with its row actions."""
        return CostCenterProjectActionsSection(self.page)

    @property
    def heading(self):
        """Heading with the cost center's name."""
        return self.page.get_by_role("heading", level=1)

    @step
    def should_show_name(self, name: str):
        """Verify the page is the detail page of the cost center."""
        expect(self.heading).to_have_text(name, timeout=15000)
        return self

    @step
    def should_show_no_used_label_or_bar_in_rollup(self):
        """Verify the rollup card has no 'Used' label and no progress bar. A '% used' label
        is accepted."""
        expect(self.budget_rollup_section.get_by_text(USED_LABEL_RE)).to_have_count(0)
        expect(self.budget_rollup_section.locator(PROGRESS_BAR_SELECTOR)).to_have_count(
            0
        )
        return self

    @step
    def should_show_spend_summary(self):
        """Verify the rollup card's 'Spend' term shows a value: an amount, or the dash that
        stands for an unknown spend."""
        expect(self.summary_value("Spend")).to_have_text(
            re.compile(r"^(—|\$[\d,]+\.\d{2})$"), timeout=15000
        )
        return self

    @step
    def should_show_total_budget(self, total_budget: float):
        """Verify the rollup card's Total budget figure."""
        expect(self.summary_value("Total budget")).to_have_text(
            format_money(total_budget), timeout=15000
        )
        return self

    @step
    def should_show_category_hard_limit(self, category_label: str, hard_limit: float):
        """Verify the hard limit of a category card ('<spend> / <hard limit>'), whatever
        the spend shows."""
        expect(self.category_metric(category_label, "Spend / hard limit")).to_have_text(
            re.compile(rf"/\s*{re.escape(format_money(hard_limit))}$"),
            timeout=15000,
        )
        return self
