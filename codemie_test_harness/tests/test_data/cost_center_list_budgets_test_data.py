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

"""Test data for the cost center list budget figures tests.

Every project gets different amounts, so a sum that drops or double counts a project cannot
give the expected figure by accident.
"""

# The ten fields of the per-category entry that the budget rollup already returns.
BUDGET_ENTRY_FIELDS = (
    "budget_category",
    "budget_duration",
    "soft_budget",
    "max_budget",
    "member_count",
    "allocated_member_budget_total",
    "current_spending",
    "spend_unavailable",
    "spend_partial",
    "spend_missing_amount",
)

LONG_RESET_WINDOW = "30d"
SHORT_RESET_WINDOW = "7d"

# Project one has every category, project two only the platform one, project three has
# platform and cli on a shorter reset window and no premium_models.
LIST_PROJECT_ONE_ALL_CATEGORIES = {
    "platform": {"max_budget": 50.0, "soft_budget": 40.0},
    "cli": {"max_budget": 10.0, "soft_budget": 8.0},
    "premium_models": {"max_budget": 3.0, "soft_budget": 2.0},
}
LIST_PROJECT_TWO_PLATFORM_ONLY = {
    "platform": {"max_budget": 25.0, "soft_budget": 20.0},
}
LIST_PROJECT_THREE_SHORT_WINDOW = {
    "platform": {"max_budget": 15.0, "soft_budget": 12.0},
    "cli": {"max_budget": 5.0, "soft_budget": 4.0},
}

# (budget_category, budget_duration) -> (soft_budget, max_budget) of the cost center entry.
EXPECTED_LIST_BUDGET_FIGURES = {
    ("platform", LONG_RESET_WINDOW): (60.0, 75.0),
    ("platform", SHORT_RESET_WINDOW): (12.0, 15.0),
    ("cli", LONG_RESET_WINDOW): (8.0, 10.0),
    ("cli", SHORT_RESET_WINDOW): (4.0, 5.0),
    ("premium_models", LONG_RESET_WINDOW): (2.0, 3.0),
}

# Full page of ten cost centers: seven budgeted (one project each, every one with different
# limits, some with a cli or premium_models budget, some on the short reset window), one with
# an unbudgeted project and two without projects. ``expected`` maps (budget_category,
# budget_duration) to (soft_budget, max_budget) of that cost center's own entry.
FULL_PAGE_BUDGETED = [
    {
        "categories": {"platform": {"max_budget": 10.0, "soft_budget": 5.0}},
        "duration": LONG_RESET_WINDOW,
        "expected": {("platform", LONG_RESET_WINDOW): (5.0, 10.0)},
    },
    {
        "categories": {"platform": {"max_budget": 20.0, "soft_budget": 12.0}},
        "duration": LONG_RESET_WINDOW,
        "expected": {("platform", LONG_RESET_WINDOW): (12.0, 20.0)},
    },
    {
        "categories": {
            "platform": {"max_budget": 30.0, "soft_budget": 18.0},
            "cli": {"max_budget": 8.0, "soft_budget": 4.0},
        },
        "duration": LONG_RESET_WINDOW,
        "expected": {
            ("platform", LONG_RESET_WINDOW): (18.0, 30.0),
            ("cli", LONG_RESET_WINDOW): (4.0, 8.0),
        },
    },
    {
        "categories": {"platform": {"max_budget": 40.0, "soft_budget": 24.0}},
        "duration": SHORT_RESET_WINDOW,
        "expected": {("platform", SHORT_RESET_WINDOW): (24.0, 40.0)},
    },
    {
        "categories": {
            "platform": {"max_budget": 50.0, "soft_budget": 30.0},
            "cli": {"max_budget": 12.0, "soft_budget": 6.0},
            "premium_models": {"max_budget": 6.0, "soft_budget": 3.0},
        },
        "duration": LONG_RESET_WINDOW,
        "expected": {
            ("platform", LONG_RESET_WINDOW): (30.0, 50.0),
            ("cli", LONG_RESET_WINDOW): (6.0, 12.0),
            ("premium_models", LONG_RESET_WINDOW): (3.0, 6.0),
        },
    },
    {
        "categories": {
            "platform": {"max_budget": 60.0, "soft_budget": 36.0},
            "cli": {"max_budget": 14.0, "soft_budget": 7.0},
        },
        "duration": SHORT_RESET_WINDOW,
        "expected": {
            ("platform", SHORT_RESET_WINDOW): (36.0, 60.0),
            ("cli", SHORT_RESET_WINDOW): (7.0, 14.0),
        },
    },
    {
        "categories": {
            "platform": {"max_budget": 70.0, "soft_budget": 42.0},
            "premium_models": {"max_budget": 9.0, "soft_budget": 5.0},
        },
        "duration": LONG_RESET_WINDOW,
        "expected": {
            ("platform", LONG_RESET_WINDOW): (42.0, 70.0),
            ("premium_models", LONG_RESET_WINDOW): (5.0, 9.0),
        },
    },
]
FULL_PAGE_UNBUDGETED_COST_CENTERS = 1
FULL_PAGE_EMPTY_COST_CENTERS = 2
FULL_PAGE_SIZE = 10
