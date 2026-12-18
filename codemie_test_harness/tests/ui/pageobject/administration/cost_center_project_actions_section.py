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

"""The 'Linked projects' section of the Cost Center Details page: budgets text, no 'Used'
column, and the assign, unassign and open-project actions.

Extends `CostCenterLinkedProjectsSection` without changing it. The assign dialog is a
PrimeReact multi-select with a search box; its options are the unassigned projects that match
the search (two characters or more).
"""

from playwright.sync_api import expect
from reportportal_client import step

from codemie_test_harness.tests.ui.pageobject.administration.cost_center_budgets_list_page import (
    PROGRESS_BAR_SELECTOR,
    USED_RE,
)
from codemie_test_harness.tests.ui.pageobject.administration.cost_center_linked_projects_section import (
    CostCenterLinkedProjectsSection,
)
from codemie_test_harness.tests.ui.pageobject.administration.project_details_page import (
    ProjectDetailsPage,
)
from codemie_test_harness.tests.ui.utils.budget_cell import (
    BudgetLine,
    budget_cell_pattern,
)


def _is_project_write(project_name: str):
    """Predicate: a request that changes the project (not a read of it)."""
    return lambda response: (
        response.request.method in ("PUT", "PATCH", "POST")
        and f"/v1/projects/{project_name}" in response.url
    )


class CostCenterProjectActionsSection(CostCenterLinkedProjectsSection):
    """Linked projects of a cost center: the Budgets text and the row actions."""

    # ── Locators ──────────────────────────────────────────────────────────────

    @property
    def column_headers(self):
        """The column headers of the linked projects table."""
        return self.section.get_by_role("columnheader")

    @property
    def assign_button(self):
        """'Assign to Cost Center' button of the section."""
        return self.section.get_by_role("button", name="Assign to Cost Center")

    @property
    def assign_dialog(self):
        """The 'Assign Project to Cost Center' dialog."""
        return self.page.get_by_role("dialog", name="Assign Project to Cost Center")

    @property
    def unassign_dialog(self):
        """The 'Unassign Project?' confirmation dialog."""
        return self.page.get_by_role("dialog", name="Unassign Project?")

    def project_name_button(self, project_name: str):
        """The button with a project's name in its row."""
        return self.project_row(project_name).get_by_role(
            "button", name=project_name, exact=True
        )

    # ── Actions ───────────────────────────────────────────────────────────────

    @step
    def click_project_name(self, project_name: str):
        """Click a project's name in its row."""
        self.project_name_button(project_name).click()
        return self

    @step
    def unassign_project(self, project_name: str):
        """Click 'Unassign' in a project's row, confirm the dialog and wait for the update."""
        self.project_row(project_name).get_by_role(
            "button", name="Unassign", exact=True
        ).click()
        expect(self.unassign_dialog).to_be_visible(timeout=15000)
        with self.page.expect_response(_is_project_write(project_name)):
            self.unassign_dialog.get_by_role(
                "button", name="Unassign", exact=True
            ).click()
        return self

    @step
    def assign_project(self, project_name: str):
        """Search the project in the assign dialog, select it, confirm and wait for the update."""
        self.assign_button.click()
        expect(self.assign_dialog).to_be_visible(timeout=15000)
        # The multi-select root has no role or test id (a DIV with an id); its combobox input
        # is not clickable.
        self.assign_dialog.locator("#projects").click()
        search = self.page.get_by_role("searchbox", name="Search projects")
        expect(search).to_be_visible(timeout=15000)
        search.fill(project_name)
        option = self.page.get_by_role("option", name=project_name)
        expect(option).to_be_visible(timeout=15000)
        option.click()
        expect(option.get_by_role("checkbox")).to_be_checked()
        # The options overlay sits over the dialog's buttons; the dialog's own heading is the
        # one neutral target inside it that closes the overlay without closing the dialog.
        self.assign_dialog.get_by_role("heading").click()
        with self.page.expect_response(_is_project_write(project_name)):
            self.assign_dialog.get_by_role("button", name="Assign", exact=True).click()
        expect(self.assign_dialog).to_be_hidden(timeout=15000)
        return self

    # ── Assertions ────────────────────────────────────────────────────────────

    @step
    def should_show_no_used_column_or_bar(self):
        """Verify the table has no 'Used' column header and the section, expanded rows
        included, shows no text 'Used' and no progress bar."""
        expect(self.column_headers.filter(has_text=USED_RE)).to_have_count(0)
        expect(self.section).not_to_contain_text(USED_RE)
        expect(self.section.locator(PROGRESS_BAR_SELECTOR)).to_have_count(0)
        return self

    @step
    def should_show_budget_lines(self, project_name: str, lines: list[BudgetLine]):
        """Verify a project's Budgets cell holds exactly these lines, in this order."""
        expect(self.budgets_cell(project_name)).to_have_text(
            budget_cell_pattern(lines), timeout=15000
        )
        return self

    @step
    def should_not_list_project(self, project_name: str):
        """Verify a project has no row in the table."""
        expect(self.project_row(project_name)).to_have_count(0, timeout=15000)
        return self

    @step
    def should_show_unassigned_toast(self, project_name: str):
        """Verify the toast that confirms a project left the cost center."""
        self.toast.should_show(f"Project {project_name} unassigned from cost center")
        return self

    @step
    def should_be_on_project_page(self, project_name: str):
        """Verify the project's detail page opened: its URL and its heading with the name."""
        project_page = ProjectDetailsPage(self.page)
        project_page.should_be_on_project_details_page(project_name)
        expect(project_page.project_heading).to_have_text(project_name, timeout=15000)
        return self
