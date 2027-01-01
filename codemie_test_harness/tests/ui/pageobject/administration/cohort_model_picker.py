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

"""The model table and default model field of a cohort, in the Assign models popup and on the
Models tab."""

from playwright.sync_api import Locator, expect
from reportportal_client import step

from codemie_test_harness.tests.ui.test_data.cohorts_ui_test_data import CohortModel


class CohortModelPicker:
    """Model table inside ``root``, the popup or the page content."""

    def __init__(self, page, root: Locator):
        self.page = page
        self.root = root

    @property
    def search_input(self) -> Locator:
        """'Search models' box; it matches the label and the name."""
        return self.root.get_by_role("textbox", name="Search models")

    @property
    def default_model_field(self) -> Locator:
        """'Cohort default model' select, by the id its label points to."""
        return self.root.locator("#project-default-model")

    @property
    def save_button(self) -> Locator:
        """'Save' button."""
        return self.root.get_by_role("button", name="Save", exact=True)

    @property
    def error(self) -> Locator:
        """Error of a refused save."""
        return self.root.get_by_role("alert")

    def _checkbox(self, model: CohortModel) -> Locator:
        """Narrow the table to the model and return its checkbox."""
        self.search_input.fill(model.name)
        return (
            self.root.get_by_role("row")
            .filter(has=self.page.get_by_text(model.label, exact=True))
            .get_by_role("checkbox")
        )

    @step
    def set_ticked(self, ticked: bool, *models: CohortModel):
        """Tick or untick the models."""
        for model in models:
            checkbox = self._checkbox(model)
            expect(checkbox).to_be_checked(checked=not ticked)
            checkbox.click()
            expect(checkbox).to_be_checked(checked=ticked)
        self.search_input.fill("")
        return self

    @step
    def choose_default(self, model: CohortModel):
        """Choose the default model."""
        self.default_model_field.click()
        self.page.get_by_role("option", name=model.label, exact=True).click()
        return self.should_have_default(model)

    @step
    def save(self):
        """Press Save."""
        self.save_button.click()
        return self

    @step
    def should_have_ticked(self, ticked: bool, *models: CohortModel):
        """Each model is listed, and is ticked or not."""
        for model in models:
            expect(self._checkbox(model)).to_be_checked(checked=ticked, timeout=15000)
        self.search_input.fill("")
        return self

    @step
    def should_have_default(self, model: CohortModel):
        """The default model field shows the model."""
        expect(self.default_model_field.locator(".p-dropdown-label")).to_have_text(
            model.label
        )
        return self

    @step
    def should_not_allow_saving(self):
        """Save is disabled."""
        expect(self.save_button).to_be_disabled()
        return self

    @step
    def should_show_error(self, text: str):
        """The save is refused with this text."""
        expect(self.error.filter(has_text=text)).to_be_visible()
        return self
