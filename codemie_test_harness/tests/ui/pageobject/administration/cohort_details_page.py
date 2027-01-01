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

"""Page object for the details page of a cohort: the Overview, Members and Models tabs."""

import re

from playwright.sync_api import Locator, expect
from reportportal_client import step

from codemie_test_harness.tests.ui.pageobject.administration.cohort_model_picker import (
    CohortModelPicker,
)
from codemie_test_harness.tests.ui.pageobject.administration.cohorts_base_page import (
    CohortsBasePage,
    cohort_address,
    cohort_request,
)
from codemie_test_harness.tests.ui.test_data.cohorts_ui_test_data import (
    NO_RESTRICTION,
)


class CohortDetailsPage(CohortsBasePage):
    """Details of one cohort; the table is the one of the Members tab."""

    TABLE_REQUEST = re.compile(r"/v1/admin/cohorts/[^/]+/members(\?|$)")
    COLUMNS = ("User", "Country", "Job title")

    # ── Locators ──────────────────────────────────────────────────────────────

    @property
    def tabs(self) -> Locator:
        """Buttons of the 'Cohort sections' navigation."""
        return self.page.get_by_role("navigation", name="Cohort sections").get_by_role(
            "button"
        )

    @property
    def search_input(self) -> Locator:
        """Search box of the Members tab, found by its placeholder."""
        return self.content.get_by_placeholder("Search", exact=True)

    @property
    def edit_cohort_button(self) -> Locator:
        """'Edit Cohort' in the header, for custom cohorts."""
        return self.content.get_by_role("button", name="Edit Cohort", exact=True)

    @property
    def rules_card(self) -> Locator:
        """'Rules summary' of the Overview tab."""
        return self.page.get_by_role("region", name="Rules summary", exact=True)

    @property
    def edit_models_button(self) -> Locator:
        """'Edit' of the Models tab."""
        return self.content.get_by_role("button", name="Edit", exact=True)

    @property
    def models(self) -> CohortModelPicker:
        """Model table of the Models tab."""
        return CohortModelPicker(self.page, self.content)

    def overview_value(self, label: str) -> Locator:
        """Value under the label in the 'Cohort' card."""
        return (
            self.page.get_by_role("region", name="Cohort", exact=True)
            .get_by_text(label, exact=True)
            .locator("xpath=following-sibling::div")
        )

    # ── Actions ───────────────────────────────────────────────────────────────

    @step
    def open_overview(self, cohort_id: str):
        """Open the Overview tab by its address."""
        return self.open_address(cohort_address(cohort_id))

    @step
    def open_members(self, cohort_id: str):
        """Open the Members tab by its address and wait for the members."""
        with self._table_reloaded(page=0):
            self.open_address(cohort_address(cohort_id, "/members"))
        return self

    @step
    def open_models(self, cohort_id: str):
        """Open the Models tab by its address."""
        self.open_address(cohort_address(cohort_id, "/models"))
        return self.should_show_text("Model configuration")

    @step
    def edit_models(self) -> CohortModelPicker:
        """Press Edit on the Models tab."""
        self.edit_models_button.click()
        return self.models

    @step
    def clear_models(self, name: str):
        """Press Clear and confirm; the dialog names the cohort."""
        self.content.get_by_role("button", name="Clear", exact=True).click()
        confirmation = self.dialog("Clear models?")
        expect(confirmation).to_contain_text(f'Clear the models assigned to "{name}"?')
        confirmation.get_by_role("button", name="Clear", exact=True).click()
        expect(confirmation).to_be_hidden()
        return self

    @step
    def serve_members_total(self, cohort_id: str, total: int):
        """Report a larger member total, so a cohort of a few members gets a pager."""

        def rewrite(route):
            response = route.fetch()
            route.fulfill(response=response, json={**response.json(), "total": total})

        return self._answer(cohort_request(cohort_id, "/members"), "GET", rewrite)

    # ── Assertions ────────────────────────────────────────────────────────────

    @step
    def should_be_open(self, cohort_id: str, name: str):
        """The details page of the cohort is open with its three tabs."""
        expect(self.page).to_have_url(
            re.compile(rf"{re.escape(cohort_address(cohort_id))}$")
        )
        self.should_be_titled(name)
        expect(self.tabs).to_have_text(["Overview", "Members", "Models"])
        return self

    @step
    def should_show_in_overview(self, label: str, value: str):
        """The 'Cohort' card shows the value under the label."""
        expect(self.overview_value(label)).to_have_text(value, timeout=15000)
        return self

    @step
    def should_show_attributes_in_overview(self, labels: tuple[str, ...], value: str):
        """Every attribute in the 'Cohort' card reads the value."""
        for label in labels:
            self.should_show_in_overview(label, value)
        return self

    @step
    def should_show_rules(self, texts: tuple[str, ...]):
        """The Overview tab shows each of the texts among the rules."""
        for text in texts:
            expect(self.rules_card).to_contain_text(text)
        return self

    @step
    def should_not_offer_editing(self):
        """The page has no 'Edit Cohort' button."""
        expect(self.edit_cohort_button).to_have_count(0)
        return self

    @step
    def should_describe_members_as(self, text: str):
        """The Overview tab contains the text about the members."""
        expect(self.content).to_contain_text(text, timeout=15000)
        return self

    @step
    def should_list_members(self, emails: list[str]):
        """The Members tab lists exactly these users."""
        expect(self.rows).to_have_count(len(emails), timeout=15000)
        for email in emails:
            expect(self.rows.filter(has_text=email)).to_have_count(1)
        return self

    @step
    def should_be_read_only(self):
        """No control of the Members tab ticks, adds or removes a member."""
        expect(self.content.get_by_role("checkbox")).to_have_count(0)
        expect(self.rows.get_by_role("button")).to_have_count(0)
        expect(
            self.content.get_by_role(
                "button", name=re.compile("add|remove|delete", re.I)
            )
        ).to_have_count(0)
        return self

    @step
    def should_have_models_saved(self, count: int):
        """The Models tab left the edit mode and counts the allowed models."""
        expect(self.edit_models_button).to_be_visible(timeout=15000)
        expect(
            self.content.get_by_text(re.compile(rf"^{count} of \d+ models allowed$"))
        ).to_be_visible()
        return self

    @step
    def should_have_no_restriction(self):
        """The Models tab says the cohort has no models."""
        return self.should_show_text(NO_RESTRICTION)
