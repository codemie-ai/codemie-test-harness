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

"""UI tests for changing a project's owner from the projects list.

Covers:
  TC-001  "Change ownership" in the row actions menu: shown to a platform admin and to a
          project admin of the project, hidden from a plain member
  TC-002  Changing the owner through the popup: toast, closed popup, new owner on the details page
  TC-003  "No users found" is not shown while the user search is still running (known bug)
  TC-004  "No users found" is not shown after the user search failed (known bug)

Projects and users are created through the API (`ownership_project`, `platform_user`) and
removed by their fixtures; the browser only drives the flow under test.
"""

import pytest
from hamcrest import assert_that, equal_to

from codemie_test_harness.tests.ui.pageobject.administration.change_ownership_modal_page import (
    ChangeOwnershipModalPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.project_details_page import (
    ProjectDetailsPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.project_management_page import (
    ProjectManagementPage,
)
from codemie_test_harness.tests.ui.test_data.project_ownership_ui_test_data import (
    CHANGE_OWNERSHIP_VISIBILITY,
    CHANGE_OWNERSHIP_VISIBILITY_IDS,
    NO_USERS_FOUND_AFTER_FAILURE_DEFECT,
    NO_USERS_FOUND_WHILE_LOADING_DEFECT,
    USER_SEARCH_FAILURE_MESSAGE,
)
from codemie_test_harness.tests.utils.cli_insights_utils import KnownDefectSymptom


@pytest.mark.ui
@pytest.mark.prod_regression
@pytest.mark.project
@pytest.mark.parametrize(
    "acting_credentials, change_ownership_visible",
    CHANGE_OWNERSHIP_VISIBILITY,
    ids=CHANGE_OWNERSHIP_VISIBILITY_IDS,
    indirect=["acting_credentials"],
)
@pytest.mark.oss_standalone
def test_change_ownership_menu_item_visibility(
    page, ownership_project, acting_credentials, change_ownership_visible
):
    """
    platform admin and a project admin, and does not offer it to a plain member.
    """
    projects_page = ProjectManagementPage(page).navigate_to()
    projects_page.search_for(ownership_project.name)

    projects_page.open_row_action_menu(ownership_project.name)

    projects_page.should_offer_change_ownership(change_ownership_visible)


@pytest.mark.ui
@pytest.mark.prod_regression
@pytest.mark.project
@pytest.mark.oss_standalone
def test_change_project_owner_through_popup(
    page, client, project_utils, platform_user, ownership_project
):
    """
    until a new owner is picked, confirming shows the toast and closes the popup, and the new
    owner is persisted and shown as "Owned by" on the project details page.
    """
    new_owner_email, new_owner_id, new_owner_client = (
        platform_user.email,
        platform_user.user_id,
        platform_user.client,
    )
    current_owner = client.users.about_me()
    new_owner_name = new_owner_client.users.about_me().name
    projects_page = ProjectManagementPage(page).navigate_to()
    projects_page.search_for(ownership_project.name)
    modal = ChangeOwnershipModalPage(page)

    projects_page.click_change_ownership(ownership_project.name)

    modal.should_be_visible()
    modal.should_show_current_owner(f"{current_owner.name} ({current_owner.email})")
    modal.should_have_new_owner_select()
    modal.should_have_confirm_disabled()

    modal.select_new_owner(new_owner_email)
    modal.should_have_confirm_enabled()
    modal.confirm()

    projects_page.should_see_ownership_transferred_toast(new_owner_name)
    modal.should_be_closed()
    assert_that(
        project_utils.get_project_detail(ownership_project.name).created_by,
        equal_to(new_owner_id),
        "The new owner must be persisted after Confirm",
    )
    details_page = ProjectDetailsPage(page)
    details_page.navigate_to(ownership_project.name)
    details_page.should_show_owner(new_owner_name)


def _open_change_ownership_popup(page, project_name: str) -> ChangeOwnershipModalPage:
    """Open the Change Ownership popup of a project from the projects list."""
    projects_page = ProjectManagementPage(page).navigate_to()
    projects_page.search_for(project_name)
    projects_page.click_change_ownership(project_name)
    modal = ChangeOwnershipModalPage(page)
    modal.should_be_visible()
    return modal


@pytest.mark.ui
@pytest.mark.project
@pytest.mark.xfail(
    raises=KnownDefectSymptom, strict=True, reason=NO_USERS_FOUND_WHILE_LOADING_DEFECT
)
def test_new_owner_search_does_not_say_no_users_found_while_loading(
    page, client, ownership_project
):
    """
    While the user search is still running, the New owner select must not claim that no user
    was found: the searched user exists.
    """
    existing_user_email = client.users.about_me().email
    modal = _open_change_ownership_popup(page, ownership_project.name)
    modal.hold_user_search()

    with page.expect_request(modal.is_user_search):
        modal.type_user_search(existing_user_email)
    shown_while_loading = modal.is_no_users_found_shown()
    modal.release_user_search()

    modal.should_offer_user(existing_user_email)
    if shown_while_loading:
        raise KnownDefectSymptom(
            "'No users found' is shown while the search for an existing user is running"
        )


@pytest.mark.ui
@pytest.mark.project
@pytest.mark.xfail(
    raises=KnownDefectSymptom, strict=True, reason=NO_USERS_FOUND_AFTER_FAILURE_DEFECT
)
def test_new_owner_search_does_not_say_no_users_found_after_failure(
    page, client, ownership_project
):
    """
    After a failed user search the error is shown, and the New owner select must not claim that
    no user was found.
    """
    existing_user_email = client.users.about_me().email
    modal = _open_change_ownership_popup(page, ownership_project.name)
    modal.fail_user_search(USER_SEARCH_FAILURE_MESSAGE)

    modal.type_user_search(existing_user_email)
    modal.toast.should_show_error_text(USER_SEARCH_FAILURE_MESSAGE)

    if modal.is_no_users_found_shown():
        raise KnownDefectSymptom(
            "'No users found' is shown after the search for an existing user failed"
        )
