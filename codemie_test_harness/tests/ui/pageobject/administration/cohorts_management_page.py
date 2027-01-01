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

"""Page object for Settings > Administration > Cohorts management, the cohort list."""

import re

from playwright.sync_api import Locator, expect
from reportportal_client import step

from codemie_sdk.models.cohort import Cohort
from codemie_test_harness.tests.ui.pageobject.administration.cohort_details_page import (
    CohortDetailsPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.cohort_form_page import (
    CohortFormPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.cohort_model_picker import (
    CohortModelPicker,
)
from codemie_test_harness.tests.ui.pageobject.administration.cohorts_base_page import (
    COHORTS_PATH,
    COHORTS_REQUEST,
    LOAD_TIMEOUT_MS,
    CohortsBasePage,
    cohort_request,
    is_cohort_write,
)
from codemie_test_harness.tests.ui.test_data.cohorts_ui_test_data import (
    ATTRIBUTE_COLUMNS,
    NO_RESTRICTION,
    OrphanedAssignment,
)

CONFIG_REQUEST = re.compile(r"/v1/config(\?|$)")
COHORTS_FEATURE = "features:cohortsEnabled"


class CohortsManagementPage(CohortsBasePage):
    """List of predefined and custom cohorts. Find a row by searching for its cohort's name."""

    TABLE_REQUEST = COHORTS_REQUEST
    COLUMNS = (
        "Name",
        "Status",
        "Type",
        *ATTRIBUTE_COLUMNS,
        "Members",
        "Models",
        "Actions",
    )

    # ── Locators ──────────────────────────────────────────────────────────────

    @property
    def menu_items(self) -> Locator:
        """Items of the open row menu."""
        return self.page.get_by_role("menu").get_by_role("menuitem")

    @property
    def orphan_notice(self) -> Locator:
        """Header of the notice about models left on vanished values."""
        return self.content.get_by_text(
            "These model assignments no longer match any cohort.", exact=True
        )

    @property
    def delete_dialog(self) -> Locator:
        """'Delete cohort?' dialog."""
        return self.dialog("Delete cohort?")

    def name_link(self, name: str) -> Locator:
        """Link with the cohort's name."""
        return self.content.get_by_role("link", name=name, exact=True)

    def cohort_row(self, name: str) -> Locator:
        """Row of the cohort."""
        return self.rows.filter(
            has=self.page.get_by_role("link", name=name, exact=True)
        )

    def models_popup(self, name: str) -> Locator:
        """'Assign models' popup of the cohort."""
        return self.dialog(f"Assign models — {name}")

    # ── Actions ───────────────────────────────────────────────────────────────

    @step
    def navigate_to(self):
        """Open the list."""
        self.open_address(COHORTS_PATH)
        return self.should_be_titled("Cohorts management")

    def _query_values(self, label: str) -> dict[str, list[str]]:
        query = super()._query_values(label)
        if label == "Type":
            return {"type": [value.lower() for value in query["type"]]}
        return query

    @step
    def start_new_cohort(self) -> CohortFormPage:
        """Press New cohort above the list; an empty list shows a second such button."""
        self.content.get_by_role("button", name="New cohort", exact=True).first.click()
        form = CohortFormPage(self.page)
        form.should_be_titled("New cohort")
        return form

    @step
    def open_by_name_link(self, name: str) -> CohortDetailsPage:
        """Click the cohort's name."""
        self.name_link(name).click()
        return CohortDetailsPage(self.page)

    @step
    def open_row_menu(self, name: str):
        """Open the actions menu of the cohort's row."""
        self.cohort_row(name).get_by_role("button", name="More options").click()
        expect(self.menu_items.first).to_be_visible()
        return self

    @step
    def close_row_menu(self):
        """Close the actions menu."""
        self.page.keyboard.press("Escape")
        expect(self.menu_items).to_have_count(0)
        return self

    def _choose(self, name: str, action: str):
        self.open_row_menu(name)
        self.page.get_by_role("menuitem", name=action, exact=True).click()

    @step
    def view(self, name: str) -> CohortDetailsPage:
        """Choose View in the row menu."""
        self._choose(name, "View")
        return CohortDetailsPage(self.page)

    @step
    def edit(self, name: str) -> CohortFormPage:
        """Choose Edit Cohort in the row menu."""
        self._choose(name, "Edit Cohort")
        form = CohortFormPage(self.page)
        form.should_be_titled("Edit cohort")
        return form

    @step
    def assign_models(self, name: str) -> CohortModelPicker:
        """Choose Assign models in the row menu; returns the models in the popup."""
        self._choose(name, "Assign models")
        popup = self.models_popup(name)
        expect(popup).to_be_visible()
        return CohortModelPicker(self.page, popup)

    @step
    def ask_to_delete(self, name: str):
        """Choose Delete cohort in the row menu; the dialog names the cohort."""
        self._choose(name, "Delete cohort")
        expect(self.delete_dialog).to_contain_text(
            f'Are you sure you want to delete "{name}"?'
        )
        expect(self.delete_dialog).to_contain_text("This action cannot be undone.")
        return self

    @step
    def answer_delete(self, button: str):
        """Press 'Cancel' or 'Delete' in the dialog; it closes."""
        self.delete_dialog.get_by_role("button", name=button, exact=True).click()
        expect(self.delete_dialog).to_be_hidden()
        return self

    @step
    def clear_orphan(self, orphan: OrphanedAssignment) -> str:
        """Clear the assignment and confirm; returns the address the DELETE was sent to."""
        self.content.get_by_role("listitem").filter(
            has_text=orphan.shown_as
        ).get_by_role("button", name="Clear", exact=True).click()
        confirmation = self.dialog("Clear models?")
        expect(confirmation).to_contain_text(
            f'Clear the models assigned to "{orphan.value}"?'
        )
        with self.page.expect_request(
            lambda sent: is_cohort_write(sent, "DELETE")
        ) as request:
            confirmation.get_by_role("button", name="Clear", exact=True).click()
        return request.value.url

    # ── Rewritten answers ─────────────────────────────────────────────────────

    @step
    def serve_cohort_as(self, cohort: Cohort, **changes):
        """Show the cohort with other values, in the list and when the page polls it.

        Only a Creating cohort is polled; that answer is built here, so it never settles.
        """

        def rewrite(route):
            response = route.fetch()
            body = response.json()
            for item in body["items"]:
                if item["id"] == cohort.id:
                    item.update(changes)
            route.fulfill(response=response, json=body)

        self._answer(COHORTS_REQUEST, "GET", rewrite)
        changed = {**cohort.model_dump(), **changes}
        return self._answer(
            cohort_request(cohort.id), "GET", lambda route: route.fulfill(json=changed)
        )

    @step
    def serve_orphan(self, orphan: OrphanedAssignment):
        """List the assignment as orphaned until it is cleared; the DELETE stays in the
        browser."""
        left = [orphan.body]

        def rewrite(route):
            response = route.fetch()
            route.fulfill(response=response, json={**response.json(), "orphaned": left})

        def clear(route):
            left.clear()
            route.fulfill(status=204)

        self._answer(COHORTS_REQUEST, "GET", rewrite)
        return self._answer(cohort_request(orphan.id, "/models"), "DELETE", clear)

    @step
    def serve_config_with_cohorts_off(self):
        """Report the Cohorts feature as switched off."""

        def rewrite(route):
            response = route.fetch()
            body = response.json()
            for item in body:
                if item["id"] == COHORTS_FEATURE:
                    item["settings"]["enabled"] = False
            route.fulfill(response=response, json=body)

        return self._answer(CONFIG_REQUEST, "GET", rewrite)

    # ── Assertions ────────────────────────────────────────────────────────────

    @step
    def should_show_cohort(self, name: str, **columns: str):
        """The cohort's row has these texts; ``Job_title`` stands for the column 'Job title'."""
        row = self.cohort_row(name)
        expect(row).to_have_count(1, timeout=15000)
        for column, text in columns.items():
            expect(self.cell(row, column.replace("_", " "))).to_have_text(text)
        return self

    @step
    def should_show_attributes(self, name: str, text: str):
        """Every attribute of the cohort reads the text."""
        for column in ATTRIBUTE_COLUMNS:
            expect(self.cell(self.cohort_row(name), column)).to_have_text(text)
        return self

    @step
    def should_show_mixed(self, name: str, column: str):
        """The attribute reads 'Mixed'; the members' values follow for screen readers."""
        expect(self.cell(self.cohort_row(name), column)).to_have_text(
            re.compile("^Mixed")
        )
        return self

    @step
    def should_show_models(self, name: str, models: list[str]):
        """The row counts the models, and its description names each of them."""
        cell = self.cell(self.cohort_row(name), "Models")
        expect(
            cell.get_by_role("button", name=f"{len(models)} models", exact=True)
        ).to_be_visible(timeout=15000)
        for model in models:
            expect(cell).to_contain_text(model)
        return self

    @step
    def should_show_no_restriction(self, name: str):
        """The row says the cohort has no models."""
        return self.should_show_cohort(name, Models=NO_RESTRICTION)

    @step
    def should_not_list(self, name: str):
        """The list has no row of the cohort."""
        expect(self.cohort_row(name)).to_have_count(0)
        return self

    @step
    def should_be_empty(self):
        """'No cohorts found' with a second New cohort button."""
        empty_row = self.rows.filter(
            has=self.page.get_by_text("No cohorts found", exact=True)
        )
        expect(empty_row).to_be_visible()
        expect(
            empty_row.get_by_role("button", name="New cohort", exact=True)
        ).to_be_enabled()
        return self

    @step
    def should_offer_actions(self, actions: list[str], disabled: tuple[str, ...] = ()):
        """The open row menu has exactly these actions; all but ``disabled`` can be used."""
        expect(self.menu_items).to_have_text(actions)
        for action in actions:
            expect(
                self.page.get_by_role("menuitem", name=action, exact=True)
            ).to_be_enabled(enabled=action not in disabled)
        return self

    @step
    def should_have_models_popup_open(self, name: str, is_open: bool):
        """The Assign models popup is open, or has closed."""
        expect(self.models_popup(name)).to_be_visible(visible=is_open, timeout=15000)
        return self

    @step
    def should_show_orphan(self, orphan: OrphanedAssignment):
        """The notice names the attribute, value and models of the assignment."""
        expect(self.orphan_notice).to_be_visible(timeout=15000)
        expect(
            self.content.get_by_role("listitem").filter(has_text=orphan.shown_as)
        ).to_be_visible()
        return self

    @step
    def should_show_no_orphans(self):
        """The notice is gone; it stays until the list has been read again."""
        expect(self.orphan_notice).to_have_count(0, timeout=LOAD_TIMEOUT_MS)
        return self
