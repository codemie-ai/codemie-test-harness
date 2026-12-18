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

"""Fixtures of the cost center budget display UI tests.

A test module imports them: ``from ...cost_center_display_fixtures import (  # noqa: F401``.
"""

import pytest

from codemie_test_harness.tests.utils.cost_center_display_projects import (
    CostCenterDisplayProjects,
)


# en-US pin: rollup and expanded cards format money in the browser locale, the checks read en-US.
@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    """Open the pages in an en-US browser.

    The rollup and expanded cards write money in the browser's locale, the list cells always
    in en-US; the checks read en-US figures, so the browser is pinned to it.
    """
    return {**browser_context_args, "locale": "en-US"}


@pytest.fixture
def cost_center_display_projects(
    cost_center, project_utils, admin_project_budget_utils
):
    """Creates projects linked to a cost center, with or without a budget group.

    Requests `cost_center` first, so its projects are deleted before the cost center.
    """
    projects = CostCenterDisplayProjects(project_utils, admin_project_budget_utils)
    yield projects
    projects.cleanup()
