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

"""The Cost centers management list while the page reads budget management as off.

The page reads `features:budgetManagement` from `GET /v1/config`. The flag has no runtime
override on the stand (it is not a declared setting), so this page object serves the browser
a copy of that response with the flag switched off. Nothing on the stand changes: the rewrite
lives in the browser context only. It shows how the page treats the flag, not how the backend
answers while the flag is off.
"""

import re

from playwright.sync_api import expect
from reportportal_client import step

from codemie_test_harness.tests.ui.pageobject.administration.cost_center_budgets_list_page import (
    CostCenterBudgetsListPage,
)

BUDGET_MANAGEMENT_ID = "features:budgetManagement"
CONFIG_URL = re.compile(r"/v1/config(\?.*)?$")
COLUMN_HEADERS_WITHOUT_BUDGETS = [
    "Name",
    "Description",
    "Projects",
    "Created by",
    "Created at",
    "Actions",
]
BUDGET_TEXT_RE = re.compile(r"budget|Total|\$", re.IGNORECASE)


class CostCenterBudgetsOffPage(CostCenterBudgetsListPage):
    """Administration > Cost centers management with budget management read as off."""

    flag_switched_off = False

    @step
    def serve_budget_management_off(self):
        """Serve the page the config with `features:budgetManagement` disabled, from now on."""

        def _serve(route):
            response = route.fetch()
            components = response.json()
            for component in components:
                if component.get("id") == BUDGET_MANAGEMENT_ID:
                    component["settings"]["enabled"] = False
                    self.flag_switched_off = True
            route.fulfill(response=response, json=components)

        self.page.route(CONFIG_URL, _serve)
        return self

    @step
    def should_have_read_budget_management_off(self):
        """Verify the page was served the config with the flag switched off (so a missing
        Budgets column is the page's doing, not an unrelated rewrite that missed)."""
        assert self.flag_switched_off, (
            f"The config the page read had no {BUDGET_MANAGEMENT_ID} component to switch off"
        )
        return self

    @step
    def should_show_columns_without_budgets(self):
        """Verify the table's columns are those of the list with no 'Budgets' column."""
        expect(self.column_headers).to_have_text(
            COLUMN_HEADERS_WITHOUT_BUDGETS, timeout=15000
        )
        return self

    @step
    def should_show_no_budget_text_in_row(self, name: str):
        """Verify no cell of the row holds budget text (a Total or category line, a
        '<N> project(s) without budget' text, an amount)."""
        expect(self.row(name)).not_to_contain_text(BUDGET_TEXT_RE)
        return self
