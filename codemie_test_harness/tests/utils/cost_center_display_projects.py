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

"""Projects with budgets, linked to a cost center, for tests that only read the figures.

``CostCenterBudgetProjects`` also waits for the budget provider's keys, which a test needs
only when it spends. A display test reads limits, so this helper creates the budget group
and returns without waiting on the provider; teardown cascades the project away, which
removes its budget groups.
"""

import logging
import secrets

from codemie_test_harness.tests.utils.admin_project_budget_utils import (
    AdminProjectBudgetUtils,
)
from codemie_test_harness.tests.utils.project_utils import ProjectUtils

logger = logging.getLogger(__name__)


# LiteLLM-free on purpose: display tests read limits and must run where no LiteLLM settings exist.
class CostCenterDisplayProjects:
    """Creates projects linked to a cost center, with or without a budget group."""

    def __init__(
        self,
        admin_project_utils: ProjectUtils,
        admin_project_budget_utils: AdminProjectBudgetUtils,
    ):
        self._projects = admin_project_utils
        self._budgets = admin_project_budget_utils
        self._project_names: list[str] = []

    def create(
        self,
        cost_center_id,
        categories: dict | None = None,
        budget_duration: str = "30d",
    ) -> str:
        """Create a project linked to the cost center and return its name.

        Args:
            cost_center_id: Cost center the project is linked to.
            categories: Category name to ``{"max_budget", "soft_budget"}``; no budget group
                is created when omitted.
            budget_duration: Reset window of the budget group, e.g. ``"30d"``.
        """
        # The name is tracked before the first request: a write can commit before an
        # error response reaches the client, and teardown must still find the project.
        project_name = f"autotest-project-{secrets.token_hex(4)}"
        self._project_names.append(project_name)
        self._projects.create_project(
            name=project_name, description="Autotest cost center display project"
        )
        self._projects.update_project(project_name, cost_center_id=cost_center_id)
        if categories:
            self._budgets.create_budget_group(
                project_name,
                name=f"autotest-ccdisplay-{secrets.token_hex(4)}",
                categories=categories,
                budget_duration=budget_duration,
            )
        return project_name

    def cleanup(self) -> None:
        """Delete every project created here, with its budget groups."""
        for project_name in reversed(self._project_names):
            try:
                self._projects.delete_project_cascade(project_name)
            except Exception as e:
                logger.warning(f"Failed to delete project {project_name}: {e}")
