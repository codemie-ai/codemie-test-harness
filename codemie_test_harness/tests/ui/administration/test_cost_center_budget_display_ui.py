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

"""UI tests for how cost centers show their budgets.

The list's Budgets cell shows the summed hard limits of the linked projects, a linked project
row shows the same cell as Projects management, and neither the list, the detail page nor its
linked project rows have a 'Used' column or bar. The 'Budget rollup' section needs the budget
management feature flag (useBudgetManagementEnabled) and a budget provider on the target
environment.

Covered cases:
    TC-001  No 'Used' column or bar on the list row, the detail page and its project rows
    TC-002  A project's Budgets cell reads the same on both pages and equals the project API
    TC-003  The list Budgets cell sums the budgets of the linked projects
    TC-004  Cost centers without budgets show empty-budget text, not blank and not an error

The spend of a project that has not spent is shown as '-' on this display, so the checks read
'-' where a spend stands.

Cleanup strategy: create via API (cost center first, so it is deleted last) → verify via UI
→ clean up via API.
"""

import pytest
from hamcrest import assert_that, close_to, empty, equal_to, has_length

from codemie_test_harness.tests.ui.pageobject.administration.cost_center_budget_display_details_page import (
    CostCenterBudgetDisplayDetailsPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.cost_center_budgets_list_page import (
    CostCenterBudgetsListPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.project_management_budgets_page import (
    ProjectManagementBudgetsPage,
)
from codemie_test_harness.tests.ui.test_data.cost_center_budget_display_test_data import (
    ALL_CATEGORIES,
    ALL_CATEGORIES_TOTAL,
    BUDGET_CATEGORY_LABELS,
    CLI_LABEL,
    NO_PROJECTS_TEXT,
    ONE_PROJECT_WITHOUT_BUDGET_TEXT,
    PLATFORM_LABEL,
    PLATFORM_ONLY,
    PLATFORM_ONLY_LINES,
    PREMIUM_MODELS_LABEL,
    SUM_FIRST_PROJECT,
    SUM_LINES,
    SUM_SECOND_PROJECT,
)
from codemie_test_harness.tests.ui.utils.budget_cell import BudgetLine, TOTAL_LABEL
from codemie_test_harness.tests.ui.utils.cost_center_display_fixtures import (  # noqa: F401
    browser_context_args,
    cost_center_display_projects,  # noqa: F811
)
from codemie_test_harness.tests.ui.pageobject.administration.cost_center_details_page import (
    NOT_ASSIGNED_TEXT,
)
from codemie_test_harness.tests.utils.cost_center_list_body import (
    budget_entries_by_key,
    list_item,
)
from codemie_test_harness.tests.utils.cost_center_utils import (
    get_random_cost_center_name,
)

# The check on a project's budget figures from the project API, to the cent.
_CENT = 0.005


# @case cost-center-budget-display_TC_001
# catches: a 'Used' column, bar or label coming back on the cost center list row, the detail
#          page or its linked project rows, or the budget figures dropping out with it.
# TC-001 coverage: 1-6
@pytest.mark.budget
@pytest.mark.ui
def test_cost_center_list_and_detail_show_budget_figures_without_used_column_or_bar(
    page,
    cost_center,
    cost_center_display_projects,  # noqa: F811
    cost_center_utils,
):
    """TC-001 coverage: 1-6"""
    # Steps:
    # 1. Open the list: the heading and the row of the cost center are shown
    # 2. The row and the table have no 'Used' column, text or bar
    # 3. The row's Budgets cell shows the Total and Platform lines with the hard limit 50
    # 4. Click the cost center's name: the detail page of that cost center opens
    # 5. The rollup card shows Total budget 50 and the Platform hard limit 50, with no
    #    'Used' label or bar ('% used' is accepted)
    # 6. The project row shows its Budgets lines, and neither the row nor its expanded area
    #    has a 'Used' column, text or bar

    # Setup: a cost center with one budgeted project
    name = get_random_cost_center_name()
    cc_id = cost_center(name=name)
    project = cost_center_display_projects.create(cc_id, PLATFORM_ONLY)
    cost_center_utils.wait_until_projects_assigned(cc_id, [project])

    # Steps 1-3: the list row
    list_page = CostCenterBudgetsListPage(page).navigate_to()
    list_page.should_list_cost_center(name)
    list_page.should_have_column_headers()
    list_page.should_show_budget_lines(name, PLATFORM_ONLY_LINES)
    list_page.should_show_no_used_column_or_bar_in_row(name)

    # Step 4: open the cost center
    list_page.open_cost_center(name)
    details_page = CostCenterBudgetDisplayDetailsPage(page)
    details_page.should_have_url_containing(f"/cost-centers/{cc_id}")
    details_page.should_show_name(name)

    # Step 5: the rollup card
    details_page.should_show_budget_rollup()
    details_page.should_show_total_budget(PLATFORM_ONLY_LINES[0].hard_limit)
    details_page.should_show_category_hard_limit(
        PLATFORM_LABEL, PLATFORM_ONLY_LINES[1].hard_limit
    )
    details_page.should_show_spend_summary()
    details_page.should_show_no_used_label_or_bar_in_rollup()

    # Step 6: the project row and its expanded area
    linked = details_page.linked_projects
    linked.should_list_project(project)
    linked.should_show_budget_lines(project, PLATFORM_ONLY_LINES)
    linked.expand_project(project)
    linked.should_show_expanded_category_budget(
        project,
        PLATFORM_LABEL,
        PLATFORM_ONLY["platform"]["max_budget"],
        PLATFORM_ONLY["platform"]["soft_budget"],
    )
    linked.should_show_no_used_column_or_bar()


# @case cost-center-budget-display_TC_002
# catches: a cost center row showing a project's budgets in another layout, order or figures
#          than Projects management, or figures that differ from the project's budget API.
# TC-002 coverage: 1-5
@pytest.mark.budget
@pytest.mark.ui
def test_cost_center_project_row_shows_budgets_as_projects_management_with_api_figures(
    page,
    cost_center,
    cost_center_display_projects,  # noqa: F811
    cost_center_utils,
    project_utils,
):
    """TC-002 coverage: 1-5"""
    # Steps:
    # 1. Projects management: the project's Budgets cell shows Total, Platform, CLI and
    #    Premium models, each '<spend> / <hard limit>' (the reference layout)
    # 2. The detail page row of the project shows the same labels, order and form
    # 3. The rollup card shows the Total budget and each category's hard limit, equal to
    #    the row's figures
    # 4. The project API lists the budgets of the test data
    # 5. Every figure shown equals the matching API value

    # Setup: a cost center with one project that has all three categories
    cc_id = cost_center(name=get_random_cost_center_name())
    project = cost_center_display_projects.create(cc_id, ALL_CATEGORIES)
    cost_center_utils.wait_until_projects_assigned(cc_id, [project])

    # Step 4: the project API holds the budgets of the test data
    listed = project_utils.list_projects(
        include_budgets=True, search=project, per_page=10
    ).data
    api_project = next(p for p in listed if p.name == project)
    api_budgets = {b.budget_category: b for b in api_project.budgets}
    assert_that(api_budgets.keys(), equal_to(ALL_CATEGORIES.keys()))
    for category, expected in ALL_CATEGORIES.items():
        assert_that(
            float(api_budgets[category].max_budget),
            close_to(expected["max_budget"], _CENT),
            f"{category} hard limit in the project API",
        )
        assert_that(
            float(api_budgets[category].soft_budget),
            close_to(expected["soft_budget"], _CENT),
            f"{category} soft limit in the project API",
        )

    # The figures the pages must show, from the API values
    category_lines = [
        BudgetLine(label, round(float(api_budgets[category].max_budget), 2))
        for category, label in BUDGET_CATEGORY_LABELS.items()
        if category in api_budgets
    ]
    total = round(sum(line.hard_limit for line in category_lines), 2)
    assert_that(total, close_to(ALL_CATEGORIES_TOTAL, _CENT))
    expected_lines = [BudgetLine(TOTAL_LABEL, total), *category_lines]

    # Step 1: the Projects management reference
    projects_page = ProjectManagementBudgetsPage(page).navigate_to()
    projects_page.search_for(project)
    projects_page.should_list_project(project)
    projects_page.should_show_budget_lines(project, expected_lines)

    # Steps 2 and 5: the detail page row
    details_page = CostCenterBudgetDisplayDetailsPage(page)
    details_page.navigate_to(cc_id)
    linked = details_page.linked_projects
    linked.should_list_project(project)
    linked.should_show_budget_lines(project, expected_lines)

    # Step 3: the rollup card agrees with the row
    details_page.should_show_budget_rollup()
    details_page.should_show_total_budget(total)
    for line in category_lines:
        details_page.should_show_category_hard_limit(line.label, line.hard_limit)


# @case cost-center-budget-display_TC_003
# catches: the list Budgets cell or its request summing wrongly (one project's figures instead
#          of the sums, soft limits in the cell, a Premium models line nobody budgeted), or
#          figures on a cost center whose only project has no budget.
# TC-003 coverage: 1-5
@pytest.mark.budget
@pytest.mark.ui
def test_cost_center_list_budgets_cell_sums_hard_limits_of_linked_projects_per_category(
    page,
    cost_center,
    cost_center_display_projects,  # noqa: F811
    cost_center_utils,
):
    """TC-003 coverage: 1-5"""
    # Steps (the list request is the one the page makes when it opens):
    # 1. The list request answers with both cost centers
    # 2. The summed cost center's budgets hold platform 60/75 and cli 8/10 (soft/hard), no
    #    non-zero premium models entry; hard limits add up to 85, soft ones to 68
    # 3. The cost center whose only project has no budget has no budget entries
    # 4. The list row of the cost center with two budgeted projects shows Total 85,
    #    Platform 75 (50 + 25) and CLI 10, hard limits only, and no other line
    # 5. The row of the cost center whose only project has no budget is listed, is not blank
    #    and shows no Total or category line

    # Setup: platform 50 + 25 and CLI 10 over two projects, and one cost center with a
    # project that has no budget
    summed = get_random_cost_center_name()
    summed_id = cost_center(name=summed)
    first = cost_center_display_projects.create(summed_id, SUM_FIRST_PROJECT)
    second = cost_center_display_projects.create(summed_id, SUM_SECOND_PROJECT)
    cost_center_utils.wait_until_projects_assigned(summed_id, [first, second])
    unbudgeted = get_random_cost_center_name()
    unbudgeted_id = cost_center(name=unbudgeted)
    cost_center_display_projects.create(unbudgeted_id)

    list_page = CostCenterBudgetsListPage(page)
    body = list_page.navigate_to_and_read_list()

    # Steps 1-3: the list request
    summed_item = list_item(body, summed_id)
    entries = budget_entries_by_key(summed_item)
    assert_that(summed_item["budgets"], has_length(len(entries)))
    assert_that(entries[("platform", "30d")]["soft_budget"], close_to(60.0, _CENT))
    assert_that(entries[("platform", "30d")]["max_budget"], close_to(75.0, _CENT))
    assert_that(entries[("cli", "30d")]["soft_budget"], close_to(8.0, _CENT))
    assert_that(entries[("cli", "30d")]["max_budget"], close_to(10.0, _CENT))
    assert_that(
        [
            e
            for e in summed_item["budgets"]
            if e["budget_category"] == "premium_models"
            and (e["max_budget"] or e["soft_budget"])
        ],
        empty(),
    )
    assert_that(
        sum(e["max_budget"] for e in summed_item["budgets"]), close_to(85.0, _CENT)
    )
    assert_that(
        sum(e["soft_budget"] for e in summed_item["budgets"]), close_to(68.0, _CENT)
    )
    assert_that(list_item(body, unbudgeted_id).get("budgets") or [], empty())

    # Step 4
    list_page.should_list_cost_center(summed)
    list_page.should_show_budget_lines(summed, SUM_LINES)

    # Step 5
    list_page.should_list_cost_center(unbudgeted)
    list_page.should_show_no_budget_lines(unbudgeted)


# @case cost-center-budget-display_TC_004
# catches: a blank or error Budgets cell on the list for a cost center without budgets, the
#          wording '<N> project(s) without budget' or '-' lost, or budget entries appearing
#          on the list request of such a cost center.
# TC-004 coverage: 1-3
@pytest.mark.budget
@pytest.mark.ui
def test_cost_center_list_budgets_cell_shows_empty_budget_text_without_budgets(
    page,
    cost_center,
    cost_center_display_projects,  # noqa: F811
):
    """TC-004 coverage: 1-3"""
    # Steps (the list request is the one the page makes when it opens):
    # 1. The list request answers with both cost centers, neither with budget entries
    # 2. The row of the cost center whose one project has no budget reads
    #    '1 project without budget'
    # 3. The row of the cost center without projects reads '-'

    # Setup
    unbudgeted = get_random_cost_center_name()
    unbudgeted_id = cost_center(name=unbudgeted)
    cost_center_display_projects.create(unbudgeted_id)
    empty_name = get_random_cost_center_name()
    empty_id = cost_center(name=empty_name)

    list_page = CostCenterBudgetsListPage(page)
    body = list_page.navigate_to_and_read_list()

    # Step 1
    assert_that(list_item(body, unbudgeted_id).get("budgets") or [], empty())
    assert_that(list_item(body, empty_id).get("budgets") or [], empty())

    # Step 2
    list_page.should_list_cost_center(unbudgeted)
    list_page.should_show_budgets_text(unbudgeted, ONE_PROJECT_WITHOUT_BUDGET_TEXT)

    # Step 3
    list_page.should_list_cost_center(empty_name)
    list_page.should_show_budgets_text(empty_name, NO_PROJECTS_TEXT)


# @case cost-center-budget-display_TC_004
# catches: the detail page rollup card of a cost center whose only project has no budget
#          showing a figure, a blank area or an error instead of 'not assigned'.
# TC-004 coverage: 4 (steps 1-3 are asserted by the list test above)
# TC-004 excluded: 5 (covered-elsewhere: test_rollup_card_shows_no_projects_linked_for_each_category_of_empty_cost_center, test_linked_projects_table_shows_empty_state_for_cost_center_without_projects)
@pytest.mark.budget
@pytest.mark.ui
def test_cost_center_detail_rollup_card_shows_not_assigned_for_project_without_budget(
    page,
    cost_center,
    cost_center_display_projects,  # noqa: F811
):
    """TC-004 coverage: 4"""
    # Steps:
    # 4. The detail page of a cost center whose one project has no budget loads without an
    #    error; its rollup card shows 'not assigned' for the total and each category, and the
    #    project's row shows '-' as its budgets

    # Setup
    cc_id = cost_center(name=get_random_cost_center_name())
    project = cost_center_display_projects.create(cc_id)

    details_page = CostCenterBudgetDisplayDetailsPage(page)
    details_page.navigate_to(cc_id)

    linked = details_page.linked_projects
    linked.should_list_project(project)
    details_page.should_show_budget_rollup()
    details_page.should_have_summary(
        total_budget=NOT_ASSIGNED_TEXT, spend="—", percent_used="—"
    )
    for label in (PLATFORM_LABEL, CLI_LABEL, PREMIUM_MODELS_LABEL):
        details_page.should_show_category_not_assigned(label)
    linked.should_show_no_budget_in_cell(project)
