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

"""UI test for the cost center list while budget management is off.

`features:budgetManagement` has no runtime override on the stand, so the test serves the
browser a copy of `GET /v1/config` with the flag switched off (`page.route`). It proves how the
page treats the flag; it does not prove how the backend answers while the flag is off, and
it changes nothing on the stand.

Covered cases:
    TC-006  No Budgets column and no budget text on the cost center list (flag read as off)

Cleanup strategy: create via API (cost center first, so it is deleted last) → verify via UI
→ clean up via API.
"""

import pytest

from codemie_test_harness.tests.ui.pageobject.administration.cost_center_budgets_off_page import (
    CostCenterBudgetsOffPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.project_management_budgets_page import (
    ProjectManagementBudgetsPage,
)
from codemie_test_harness.tests.ui.utils.cost_center_display_fixtures import (  # noqa: F401
    cost_center_display_projects,
)
from codemie_test_harness.tests.utils.cost_center_utils import (
    get_random_cost_center_name,
)


# @case cost-center-budget-display_TC_006
# catches: the cost center list still showing a Budgets column or budget text (such as
#          '1 project without budget') while the page reads budget management as off.
# TC-006 coverage: 1-2
@pytest.mark.budget
@pytest.mark.ui
def test_cost_center_list_shows_no_budgets_column_or_text_when_budget_management_is_off(
    page,
    cost_center,
    cost_center_display_projects,  # noqa: F811
):
    """TC-006 coverage: 1-2 (the flag is served to the page, not set on the stand)"""
    # Steps:
    # 0. Precondition probe: Projects management shows no Budgets column and no Budgets
    #    filter under the same switched-off flag
    # 1. Open the cost center list: its heading and the row of the cost center are shown
    # 2. The table has no Budgets column and the row has no budget text

    # Setup: a cost center with one project that has no budget
    name = get_random_cost_center_name()
    cc_id = cost_center(name=name)
    cost_center_display_projects.create(cc_id)

    list_page = CostCenterBudgetsOffPage(page).serve_budget_management_off()

    # Precondition probe
    projects_page = ProjectManagementBudgetsPage(page).navigate_to()
    projects_page.should_show_no_budgets_column_or_filter()

    # Step 1
    list_page.navigate_to()
    list_page.should_have_read_budget_management_off()
    list_page.should_list_cost_center(name)

    # Step 2
    list_page.should_show_columns_without_budgets()
    list_page.should_show_no_budget_text_in_row(name)
