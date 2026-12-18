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

"""Test data for the cost center budget display UI tests."""

from codemie_test_harness.tests.ui.utils.budget_cell import BudgetLine, TOTAL_LABEL

PLATFORM_LABEL = "Platform"
CLI_LABEL = "CLI"
PREMIUM_MODELS_LABEL = "Premium models"
BUDGET_CATEGORY_LABELS = {
    "platform": PLATFORM_LABEL,
    "cli": CLI_LABEL,
    "premium_models": PREMIUM_MODELS_LABEL,
}

# One project with a platform budget: soft 40, hard 50.
PLATFORM_ONLY = {"platform": {"max_budget": 50.0, "soft_budget": 40.0}}
PLATFORM_ONLY_LINES = [
    BudgetLine(TOTAL_LABEL, 50.0),
    BudgetLine(PLATFORM_LABEL, 50.0),
]

# Two projects of one cost center: the first has platform and CLI, the second only platform.
# The cell sums the hard limits per category: platform 50 + 25, CLI 10, Total 85.
SUM_FIRST_PROJECT = {
    "platform": {"max_budget": 50.0, "soft_budget": 40.0},
    "cli": {"max_budget": 10.0, "soft_budget": 8.0},
}
SUM_SECOND_PROJECT = {"platform": {"max_budget": 25.0, "soft_budget": 20.0}}
SUM_LINES = [
    BudgetLine(TOTAL_LABEL, 85.0),
    BudgetLine(PLATFORM_LABEL, 75.0),
    BudgetLine(CLI_LABEL, 10.0),
]

# One project with all three categories.
ALL_CATEGORIES = {
    "platform": {"max_budget": 50.0, "soft_budget": 40.0},
    "cli": {"max_budget": 10.0, "soft_budget": 8.0},
    "premium_models": {"max_budget": 3.0, "soft_budget": 2.0},
}
ALL_CATEGORIES_TOTAL = 63.0

# The Budgets text of a cost center whose projects have no budget, and of one without projects.
ONE_PROJECT_WITHOUT_BUDGET_TEXT = "1 project without budget"
NO_PROJECTS_TEXT = "-"
