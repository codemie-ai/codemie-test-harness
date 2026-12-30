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

"""Page object for the New cohort and Edit cohort pages, which share one form."""

import re

from playwright.sync_api import Locator, expect
from reportportal_client import step

from codemie_test_harness.tests.ui.pageobject.administration.cohorts_base_page import (
    COHORTS_PATH,
    COHORTS_REQUEST,
    USERS_REQUEST,
    CohortsBasePage,
    cohort_request,
    is_cohort_write,
)

# Id of a cohort that exists only in the answers of ``serve_failed_creation``.
FAKE_COHORT_ID = "autotest-not-created"


class CohortFormPage(CohortsBasePage):
    """Name field, user table and selection counter."""

    TABLE_REQUEST = USERS_REQUEST
    COLUMNS = (
        "Select",
        "Name",
        "Email",
        "Country",
        "Job title",
        "Primary skill",
        "Job title group",
    )

    # ── Locators ──────────────────────────────────────────────────────────────

    @property
    def name_input(self) -> Locator:
        """'Cohort name' field."""
        return self.content.get_by_role("textbox", name="Cohort name")

    @property
    def counter(self) -> Locator:
        """'N selected', with the added and removed users on the edit page."""
        return self.content.get_by_text(re.compile(r"^[\d,]+ selected"))

    @property
    def page_checkbox(self) -> Locator:
        """Checkbox in the table header; it ticks the shown page."""
        return self.content.locator("thead").get_by_role("checkbox")

    @property
    def ticked_rows(self) -> Locator:
        """Rows of the shown page whose user is ticked."""
        return self.rows.filter(has=self.page.get_by_role("checkbox", checked=True))

    @property
    def cancel_button(self) -> Locator:
        """'Cancel' of the form."""
        return self.content.get_by_role("button", name="Cancel", exact=True)

    @property
    def save_button(self) -> Locator:
        """'Save' of the edit page."""
        return self.content.get_by_role("button", name="Save", exact=True)

    @property
    def leave_dialog(self) -> Locator:
        """'Unsaved changes' dialog."""
        return self.dialog("Unsaved changes")

    def create_button_with(self, count: int) -> Locator:
        """'Create (N)' button."""
        return self.content.get_by_role("button", name=f"Create ({count})", exact=True)

    def select_all_button(self, total: int) -> Locator:
        """'Select all N users', offered on a fully ticked page of a filtered table."""
        return self.content.get_by_role(
            "button", name=f"Select all {total} users", exact=True
        )

    def user_row(self, email: str) -> Locator:
        """Row of the user."""
        return self.rows.filter(has_text=email)

    # ── Actions ───────────────────────────────────────────────────────────────

    @step
    def navigate_to(self):
        """Open the New cohort page and wait for its users."""
        with self._table_reloaded(page=0):
            self.open_address(f"{COHORTS_PATH}/new")
        return self.should_be_titled("New cohort")

    @step
    def enter_name(self, name: str):
        """Fill the name."""
        self.name_input.fill(name)
        return self

    @step
    def set_ticked(self, email: str, ticked: bool):
        """Tick or untick a user of the shown page."""
        checkbox = self.user_row(email).get_by_role("checkbox")
        expect(checkbox).to_be_checked(checked=not ticked)
        checkbox.click()
        expect(checkbox).to_be_checked(checked=ticked)
        return self

    @step
    def find_and_tick(self, *emails: str):
        """Search for each user and tick it."""
        for email in emails:
            self.search(email)
            self.set_ticked(email, True)
        return self

    @step
    def tick_page(self):
        """Tick every user of the shown page with the header checkbox."""
        self.page_checkbox.click()
        expect(self.ticked_rows).to_have_count(self.rows.count())
        return self

    @step
    def select_all(self, total: int):
        """Press 'Select all N users'."""
        self.select_all_button(total).click()
        return self

    @step
    def create(self, count: int):
        """Press 'Create (N)'."""
        self.create_button_with(count).click()
        return self

    @step
    def create_without_sending(self, count: int) -> dict:
        """Press 'Create (N)' and return the request body; the request stays in the browser."""
        self._answer(COHORTS_REQUEST, "POST", lambda route: route.abort())
        with self.page.expect_request(
            lambda sent: is_cohort_write(sent, "POST")
        ) as request:
            self.create(count)
        return request.value.post_data_json

    @step
    def save(self):
        """Press Save on the edit page."""
        self.save_button.click()
        return self

    @step
    def cancel(self, message: str):
        """Press Cancel; the page asks for confirmation with this message."""
        self.cancel_button.click()
        expect(self.leave_dialog).to_contain_text(message)
        return self

    @step
    def answer_leaving(self, button: str):
        """Press 'Cancel' (stay) or 'Discard changes' (leave); the dialog closes."""
        self.leave_dialog.get_by_role("button", name=button, exact=True).click()
        expect(self.leave_dialog).to_be_hidden()
        return self

    # ── Rewritten answers ─────────────────────────────────────────────────────

    @step
    def serve_failed_creation(self, name: str, reason: str):
        """Accept the creation in the browser, then report that it failed for this reason."""
        accepted = {
            "id": FAKE_COHORT_ID,
            "name": name,
            "status": "Creating",
            "failure_reason": None,
            "member_count": 0,
        }
        failed = {
            **accepted,
            "type": "custom",
            "attributes": {},
            "models": None,
            "default_model": None,
            "status": "Failed",
            "failure_reason": reason,
        }
        self._answer(
            COHORTS_REQUEST,
            "POST",
            lambda route: route.fulfill(status=202, json=accepted),
        )
        return self._answer(
            cohort_request(FAKE_COHORT_ID),
            "GET",
            lambda route: route.fulfill(json=failed),
        )

    # ── Assertions ────────────────────────────────────────────────────────────

    @step
    def should_have_name(self, name: str):
        """The name field holds the name."""
        expect(self.name_input).to_have_value(name)
        return self

    @step
    def should_count(self, text: str):
        """The counter reads the text, such as '2 selected'."""
        expect(self.counter).to_have_text(text)
        return self

    @step
    def should_be_ticked(self, email: str):
        """The user's row is on the shown page and is ticked."""
        expect(self.user_row(email).get_by_role("checkbox")).to_be_checked()
        return self

    @step
    def should_have_ticked_rows(self, count: int):
        """That many users of the shown page are ticked."""
        expect(self.ticked_rows).to_have_count(count)
        return self

    @step
    def should_start_with_ticked(self, emails: list[str]):
        """The first rows are these users, in any order, all ticked."""
        for position, _ in enumerate(emails):
            expect(self.rows.nth(position)).to_contain_text(
                re.compile("|".join(map(re.escape, emails))), timeout=15000
            )
        for email in emails:
            self.should_be_ticked(email)
        return self

    @step
    def should_allow_creating(self, count: int, allowed: bool):
        """'Create (N)' shows the count and is enabled or disabled."""
        expect(self.create_button_with(count)).to_be_enabled(enabled=allowed)
        return self

    @step
    def should_not_allow_saving(self):
        """Save is disabled."""
        expect(self.save_button).to_be_disabled()
        return self

    @step
    def should_show_user_without_attributes(self, email: str):
        """The search found only this user, whose attributes read '-'."""
        expect(self.rows).to_have_count(1)
        row = self.user_row(email)
        for column in ("Country", "Job title", "Primary skill", "Job title group"):
            expect(self.cell(row, column)).to_have_text("-")
        return self

    @step
    def should_have_rows(self, count: int):
        """The table shows that many users."""
        expect(self.rows).to_have_count(count)
        return self
