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

"""API tests for the budget figures on the cost center list.

GET /v1/admin/cost-centers?include_budgets=true adds, to every cost center, a ``budgets`` list
(one entry per budget category and reset period, limits summed over the linked projects) and a
``projects_without_budget`` count. Without the flag, or with no budget provider active, the
two keys are absent.

No spend data flows on the stand, so the tests assert limits (soft_budget, max_budget) and the
shape of an entry, never summed or per-key spend.

Covered cases:
    TC-001  Sums per category and reset period equal the Projects list figures
    TC-002  A cost center without projects, or with only unbudgeted projects, has empty figures
    TC-003  No budget provider: the figures are omitted (runs only on a stand without one)
    TC-004  The default list carries no figures; the flag turns them on
    Full page of cost centers: each one gets its own figures, equal to its projects' figures

Limits of the full-page test: a client cannot count the backend's database queries, so it does
not prove that the number of budget lookups stays flat as the page grows. It proves that the
batched lookup is correct on a full page: every cost center gets its own figures, with nothing
mixed up, dropped or double counted. Whether the summation code is shared with the Projects
list is a code-structure fact no API test can see; the test only shows that both lists report
the same figures. No timing assertions are made.
"""

import logging
import random
import string

import pytest
from hamcrest import (
    anything,
    assert_that,
    empty,
    equal_to,
    has_entries,
    has_key,
    has_length,
    is_not,
    only_contains,
)

from codemie_test_harness.tests.test_data.cost_center_list_budgets_test_data import (
    BUDGET_ENTRY_FIELDS,
    EXPECTED_LIST_BUDGET_FIGURES,
    FULL_PAGE_BUDGETED,
    FULL_PAGE_EMPTY_COST_CENTERS,
    FULL_PAGE_SIZE,
    FULL_PAGE_UNBUDGETED_COST_CENTERS,
    LIST_PROJECT_ONE_ALL_CATEGORIES,
    LIST_PROJECT_THREE_SHORT_WINDOW,
    LIST_PROJECT_TWO_PLATFORM_ONLY,
    LONG_RESET_WINDOW,
    SHORT_RESET_WINDOW,
)
from codemie_test_harness.tests.test_data.cost_center_rollup_test_data import (
    PROJECT_A_PLATFORM_ONLY,
)
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.cost_center_utils import (
    get_random_cost_center_name,
)

logger = logging.getLogger(__name__)

_BUDGET_KEYS = ("budgets", "projects_without_budget")


@pytest.fixture
def require_budget_provider(cost_center_utils):
    """Skip the test on a stand where no budget provider is active."""
    if not cost_center_utils.is_budget_provider_active():
        pytest.skip(
            "No budget provider is active on this stand "
            "(GET /v1/projects?has_assigned_budgets=true is refused), "
            "so the cost center list has no budget figures to check"
        )


@pytest.fixture
def require_no_budget_provider(cost_center_utils):
    """Skip the test on a stand where a budget provider is active."""
    if cost_center_utils.is_budget_provider_active():
        pytest.skip(
            "A budget provider is active on this stand "
            "(GET /v1/projects?has_assigned_budgets=true returns 200); "
            "this case needs a stand without one"
        )


@pytest.fixture
def unbudgeted_projects(project_utils):
    """Factory: projects linked to a cost center, with no budget and no provider calls."""
    created = []

    def _create(cost_center_id, count: int = 1) -> list[str]:
        names = []
        for _ in range(count):
            name = get_random_name()
            created.append(name)
            project_utils.create_project(
                name=name, description="Autotest cost center list project"
            )
            project_utils.update_project(name, cost_center_id=cost_center_id)
            names.append(name)
        return names

    yield _create

    for name in reversed(created):
        try:
            project_utils.delete_project(name)
        except Exception as e:
            logger.warning(f"Failed to delete project {name}: {e}")


def _limits(entries: dict) -> dict:
    """Entries by (category, duration) reduced to (soft_budget, max_budget), 2 decimals."""
    return {
        key: (round(e["soft_budget"], 2), round(e["max_budget"], 2))
        for key, e in entries.items()
    }


# @case cc-list-budgets_TC_001
@pytest.mark.budget
@pytest.mark.enterprise
@pytest.mark.api
def test_cost_center_list_sums_project_budgets_per_category_and_reset_period(
    require_budget_provider,
    cost_center,
    cost_center_budget_projects,
    cost_center_utils,
    project_utils,
):
    name = get_random_cost_center_name()
    cc_id = cost_center(name=name)
    budgets = [
        cost_center_budget_projects.create(
            cc_id, LIST_PROJECT_ONE_ALL_CATEGORIES, LONG_RESET_WINDOW
        ),
        cost_center_budget_projects.create(
            cc_id, LIST_PROJECT_TWO_PLATFORM_ONLY, LONG_RESET_WINDOW
        ),
        cost_center_budget_projects.create(
            cc_id, LIST_PROJECT_THREE_SHORT_WINDOW, SHORT_RESET_WINDOW
        ),
    ]
    # Budgets that have not finished syncing are left out of the figures, so wait for them.
    cost_center_utils.wait_until_projects_assigned(
        cc_id, [b.project_name for b in budgets]
    )

    body = cost_center_utils.list_cost_centers_with_budgets(search=name)
    item = cost_center_utils.list_item(body, cc_id)
    entries = cost_center_utils.budget_entries_by_key(item)

    assert_that(
        item["budgets"],
        has_length(len(EXPECTED_LIST_BUDGET_FIGURES)),
        "One entry per (category, budget_duration), no duplicates, no missing category.",
    )
    assert_that(
        _limits(entries),
        equal_to(EXPECTED_LIST_BUDGET_FIGURES),
        "Limits are the plain sums of the projects' limits per category and reset period; "
        "a project without a category adds zero to it.",
    )

    # No spend data flows on the stand: spend sums and key-level spend are not asserted.
    projects = project_utils.list_projects(
        include_budgets=True, cost_center_ids=[cc_id], per_page=10
    ).data
    assert_that(
        _limits(entries),
        equal_to(cost_center_utils.sum_project_budget_figures(projects)),
        "The cost center figures equal the sums of the same projects' Projects list figures.",
    )
    assert_that(
        item["budgets"],
        only_contains(has_entries({f: anything() for f in BUDGET_ENTRY_FIELDS})),
        "Every entry has the fields of the cost center budget summary.",
    )


# @case cc-list-budgets_TC_002
@pytest.mark.budget
@pytest.mark.enterprise
@pytest.mark.parametrize(
    "unbudgeted_count",
    [0, 2],
    ids=["no_projects", "only_unbudgeted_projects"],
)
@pytest.mark.api
def test_cost_center_list_returns_empty_figures_without_budgeted_projects(
    unbudgeted_count,
    require_budget_provider,
    cost_center,
    unbudgeted_projects,
    cost_center_utils,
):
    name = get_random_cost_center_name()
    cc_id = cost_center(name=name)
    unbudgeted_projects(cc_id, unbudgeted_count)

    body = cost_center_utils.list_cost_centers_with_budgets(search=name)
    item = cost_center_utils.list_item(body, cc_id)

    assert_that(body["pagination"]["total"], equal_to(1))
    assert_that(item["project_count"], equal_to(unbudgeted_count))
    assert_that(item, has_key("budgets"), "The key is present, not omitted.")
    assert_that(item["budgets"], equal_to([]))
    assert_that(item["projects_without_budget"], equal_to(unbudgeted_count))


# @case cc-list-budgets_TC_003
@pytest.mark.budget
@pytest.mark.enterprise
@pytest.mark.api
def test_cost_center_list_omits_budget_figures_without_budget_provider(
    require_no_budget_provider,
    cost_center,
    unbudgeted_projects,
    cost_center_utils,
):
    name = get_random_cost_center_name()
    cc_id = cost_center(name=name, description="no provider list")
    unbudgeted_projects(cc_id)

    body = cost_center_utils.list_cost_centers_with_budgets(search=name)
    item = cost_center_utils.list_item(body, cc_id)

    assert_that(body["pagination"]["total"], equal_to(1))
    assert_that(item["project_count"], equal_to(1))
    assert_that(item["description"], equal_to("no provider list"))
    assert_that(
        set(_BUDGET_KEYS) & item.keys(),
        empty(),
        "'budgets' and 'projects_without_budget' must both be omitted.",
    )


# @case cc-list-budgets_TC_004
@pytest.mark.budget
@pytest.mark.enterprise
@pytest.mark.api
def test_cost_center_list_without_budget_request_has_no_budget_fields(
    require_budget_provider,
    cost_center,
    cost_center_budget_projects,
    cost_center_utils,
):
    name = get_random_cost_center_name()
    cc_id = cost_center(name=name)
    budget = cost_center_budget_projects.create(cc_id, PROJECT_A_PLATFORM_ONLY)
    cost_center_utils.wait_until_projects_assigned(cc_id, [budget.project_name])

    plain = cost_center_utils.list_cost_centers_with_budgets(
        search=name, include_budgets=False
    )
    flagged = cost_center_utils.list_cost_centers_with_budgets(search=name)
    plain_item = cost_center_utils.list_item(plain, cc_id)
    flagged_item = cost_center_utils.list_item(flagged, cc_id)

    assert_that(plain["pagination"]["total"], equal_to(1))
    assert_that(plain["pagination"]["per_page"], equal_to(10))
    assert_that(plain_item["project_count"], equal_to(1))
    assert_that(
        set(_BUDGET_KEYS) & plain_item.keys(),
        empty(),
        "'budgets' and 'projects_without_budget' must both be absent.",
    )

    # Control: the flag adds exactly the budget keys and leaves the rest of the item as is.
    assert_that(flagged_item, has_key("budgets"))
    assert_that(flagged_item["budgets"], is_not(equal_to([])))
    assert_that(flagged_item, has_key("projects_without_budget"))
    assert_that(
        {k: v for k, v in flagged_item.items() if k not in _BUDGET_KEYS},
        equal_to(plain_item),
    )


@pytest.fixture
def full_page_cost_centers(
    cost_center, cost_center_budget_projects, unbudgeted_projects, cost_center_utils
):
    """Ten cost centers sharing a search prefix: seven budgeted, one unbudgeted, two empty.

    Returns the prefix and, by cost center id, the expected entries and the expected
    ``projects_without_budget``. Cleanup goes through the fixtures it is built from.
    """
    letters = get_random_cost_center_name().split("-")[0]
    shared = "".join(random.choice(string.ascii_lowercase) for _ in range(6))
    names = [
        f"{letters}-{shared}{string.ascii_lowercase[i]}" for i in range(FULL_PAGE_SIZE)
    ]
    ids = [cost_center(name=n) for n in names]
    budgeted_ids = ids[: len(FULL_PAGE_BUDGETED)]
    expected_entries = {}
    budget_projects = []
    for cc_id, spec in zip(budgeted_ids, FULL_PAGE_BUDGETED):
        budget_projects.append(
            cost_center_budget_projects.create(
                cc_id, spec["categories"], spec["duration"]
            )
        )
        expected_entries[str(cc_id)] = spec["expected"]
    # Budgets that have not finished syncing are left out of the figures, so wait for them.
    for cc_id, budget in zip(budgeted_ids, budget_projects):
        cost_center_utils.wait_until_projects_assigned(cc_id, [budget.project_name])

    unbudgeted_ids = ids[
        len(budgeted_ids) : len(budgeted_ids) + FULL_PAGE_UNBUDGETED_COST_CENTERS
    ]
    for cc_id in unbudgeted_ids:
        unbudgeted_projects(cc_id)
    empty_ids = ids[len(budgeted_ids) + len(unbudgeted_ids) :]
    assert len(empty_ids) == FULL_PAGE_EMPTY_COST_CENTERS
    expected_entries.update({str(cc_id): {} for cc_id in unbudgeted_ids + empty_ids})
    without_budget = {str(cc_id): 0 for cc_id in budgeted_ids + empty_ids}
    without_budget.update({str(cc_id): 1 for cc_id in unbudgeted_ids})
    return {
        "search": f"{letters}-{shared}",
        "budgeted_ids": budgeted_ids,
        "expected_entries": expected_entries,
        "expected_without_budget": without_budget,
    }


# Covers: full page batching, same data as the Projects list, suite coverage of the batched lookup
# A client cannot count database queries, so this shows the batching is correct on a full
# page (each cost center gets its own figures, nothing mixed up, dropped or double counted),
# not that the number of lookups stays flat.
@pytest.mark.budget
@pytest.mark.enterprise
@pytest.mark.api
def test_cost_center_list_full_page_gives_each_cost_center_its_own_figures(
    require_budget_provider,
    full_page_cost_centers,
    cost_center_utils,
    project_utils,
):
    page = full_page_cost_centers
    body = cost_center_utils.list_cost_centers_with_budgets(
        search=page["search"], per_page=FULL_PAGE_SIZE
    )

    assert_that(body["pagination"]["total"], equal_to(FULL_PAGE_SIZE))
    assert_that(body["data"], has_length(FULL_PAGE_SIZE), "One full page of items.")
    assert_that(
        body["data"],
        only_contains(has_key("budgets")),
        "Every item carries the budgets key.",
    )

    actual = {
        i["id"]: _limits(cost_center_utils.budget_entries_by_key(i))
        for i in body["data"]
    }
    assert_that(
        actual,
        equal_to(page["expected_entries"]),
        "Each cost center has its own entries per (category, budget_duration); "
        "empty ones have none.",
    )
    assert_that(
        {i["id"]: i["projects_without_budget"] for i in body["data"]},
        equal_to(page["expected_without_budget"]),
        "projects_without_budget is 0 for budgeted and empty cost centers, 1 for the "
        "unbudgeted one.",
    )
    assert_that(
        {str(cc_id): actual[str(cc_id)] for cc_id in page["budgeted_ids"]},
        equal_to(
            {
                str(cc_id): cost_center_utils.sum_project_budget_figures(
                    project_utils.list_projects(
                        include_budgets=True, cost_center_ids=[cc_id], per_page=10
                    ).data
                )
                for cc_id in page["budgeted_ids"]
            }
        ),
        "Each budgeted cost center's figures equal the sums of its own projects' "
        "Projects list figures.",
    )
