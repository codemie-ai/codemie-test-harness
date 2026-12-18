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

"""UI tests for the navigation and project actions of the cost center pages.

From the cost center list a person opens a cost center, expands a linked project's row, opens
the project, unassigns a project and assigns it back.

Covered cases:
    TC-005  Navigation and project actions keep working next to the budget display

Cleanup strategy: create via API (cost center first, so it is deleted last) → act via UI →
verify via API → clean up via API.
"""

import pytest
from hamcrest import assert_that, contains_inanyorder

from codemie_test_harness.tests.ui.pageobject.administration.cost_center_budget_display_details_page import (
    CostCenterBudgetDisplayDetailsPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.cost_center_budgets_list_page import (
    CostCenterBudgetsListPage,
)
from codemie_test_harness.tests.ui.test_data.cost_center_budget_display_test_data import (
    PLATFORM_LABEL,
    PLATFORM_ONLY,
)
from codemie_test_harness.tests.ui.utils.cost_center_display_fixtures import (  # noqa: F401
    browser_context_args,
    cost_center_display_projects,  # noqa: F811
)
from codemie_test_harness.tests.utils.cost_center_utils import (
    get_random_cost_center_name,
)


# @case cost-center-budget-display_TC_005
# catches: opening a cost center, expanding a row, opening a project, unassigning or assigning
#          a project breaking after the budget display change.
# TC-005 coverage: 1-7
@pytest.mark.budget
@pytest.mark.ui
def test_cost_center_detail_opens_project_and_unassigns_and_assigns_project(
    page,
    cost_center,
    cost_center_display_projects,  # noqa: F811
    cost_center_utils,
    project_utils,
):
    """TC-005 coverage: 1-7"""
    # Steps:
    # 1. Open the cost center from the list: the detail page lists both projects
    # 2. Expand the budgeted project's row: its Platform hard and soft limits are shown
    # 3. Click the project's name: the project's page opens
    # 4. Open the cost center's page again: both rows are listed
    # 5. Unassign the project without a budget: its row is gone, the other stays
    # 6. Assign it back from the dialog: its row is listed again
    # 7. The project API lists both projects under the cost center

    # Setup: a cost center with a budgeted project and one without a budget
    name = get_random_cost_center_name()
    cc_id = cost_center(name=name)
    budgeted = cost_center_display_projects.create(cc_id, PLATFORM_ONLY)
    plain = cost_center_display_projects.create(cc_id)
    cost_center_utils.wait_until_projects_assigned(cc_id, [budgeted])

    # Step 1: open the cost center from the list
    list_page = CostCenterBudgetsListPage(page).navigate_to()
    list_page.should_list_cost_center(name)
    list_page.open_cost_center(name)
    details_page = CostCenterBudgetDisplayDetailsPage(page)
    details_page.should_have_url_containing(f"/cost-centers/{cc_id}")
    linked = details_page.linked_projects
    linked.should_list_project(budgeted)
    linked.should_list_project(plain)

    # Step 2: expand the budgeted row
    linked.expand_project(budgeted)
    linked.should_show_expanded_category_budget(
        budgeted,
        PLATFORM_LABEL,
        PLATFORM_ONLY["platform"]["max_budget"],
        PLATFORM_ONLY["platform"]["soft_budget"],
    )

    # Step 3: open the project
    linked.click_project_name(budgeted)
    linked.should_be_on_project_page(budgeted)

    # Step 4: back on the cost center's page
    details_page.navigate_to(cc_id)
    linked.should_list_project(budgeted)
    linked.should_list_project(plain)

    # Step 5: unassign the project without a budget
    linked.unassign_project(plain)
    linked.should_show_unassigned_toast(plain)
    linked.should_not_list_project(plain)
    linked.should_list_project(budgeted)

    # Step 6: assign it back
    linked.assign_project(plain)
    linked.should_list_project(plain)
    linked.should_list_project(budgeted)

    # Step 7: the project API
    linked_names = [
        p.name
        for p in project_utils.list_projects(cost_center_ids=[cc_id], per_page=10).data
    ]
    assert_that(linked_names, contains_inanyorder(budgeted, plain))
