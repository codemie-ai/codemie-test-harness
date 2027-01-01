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

"""UI tests: the cohort list, its filters, row menu, Assign models popup and access to it.

The stand holds over a thousand cohorts, so a row is always found by its cohort's name. States
the platform cannot be put in are shown by rewriting its answers in the browser.
"""

import pytest
from hamcrest import assert_that, contains_inanyorder, empty, ends_with, equal_to

from codemie_test_harness.tests.ui.pageobject.administration.cohort_details_page import (
    CohortDetailsPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.cohorts_base_page import (
    COHORTS_PATH,
    COHORTS_REQUEST,
    cohort_address,
    cohort_request,
)
from codemie_test_harness.tests.ui.pageobject.administration.cohorts_management_page import (
    CohortsManagementPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.settings_sidebar_page import (
    SettingsSidebarPage,
)
from codemie_test_harness.tests.ui.test_data.cohorts_ui_test_data import (
    COHORTS_SIDEBAR_ITEM,
    CREATION_FAILURE_REASON,
    CUSTOM_COHORT_ACTIONS,
    FAILED_COHORT_ACTIONS,
    LOAD_FAILURE,
    MEMBERS_FOLLOW_ENRICHMENT,
    NO_VALUE,
    PENDING,
    PREDEFINED_COHORT_ACTIONS,
    PREDEFINED_NOT_EDITABLE,
    SAVE_FAILURE,
    OrphanedAssignment,
)
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.cohort_utils import failed_check_of

LIST_LOAD_ERROR = "Failed to load cohorts."
DETAILS_LOAD_ERROR = "Failed to load cohort."

OPENED_INSTEAD = "opened instead of the not-found page"


# ── Rows and filters ──────────────────────────────────────────────────────────


# @case cohort-management_TC_007
@pytest.mark.user
@pytest.mark.ui
def test_list_opens_from_the_sidebar_and_shows_an_own_cohort(
    page, cohort_user, second_cohort_user, cohort_models, cohort_factory
):
    models = [cohort_models["A"], cohort_models["B"]]
    cohort = cohort_factory([cohort_user.email, second_cohort_user.email], models)

    sidebar = SettingsSidebarPage(page).open_with_administration_expanded()
    sidebar.open_sidebar_item(COHORTS_SIDEBAR_ITEM)
    cohorts = CohortsManagementPage(page).should_be_on_the_list()
    cohorts.search(cohort.name)

    cohorts.should_show_cohort(cohort.name, Status="", Type="Custom", Members="2")
    cohorts.should_show_attributes(cohort.name, NO_VALUE)
    cohorts.should_show_models(cohort.name, models)


# @case cohort-management_TC_007
@pytest.mark.user
@pytest.mark.ui
def test_list_shows_the_common_attribute_value_or_mixed(
    page, cohort_utils, cohort_user, cohort_factory, small_country
):
    # Both cohorts may hold real people, so no models are ever set for them.
    by_country = {"country": [small_country]}
    same = cohort_factory.track(cohort_utils.send_create(filters=by_country))
    mixed = cohort_factory.track(
        cohort_utils.send_create(filters=by_country, chosen=[cohort_user.email])
    )
    cohort_utils.wait_until_ready(same.id)
    cohort_utils.wait_until_ready(mixed.id)
    cohorts = CohortsManagementPage(page).navigate_to()

    cohorts.search(same.name)
    cohorts.should_show_cohort(same.name, Type="Custom", Country=small_country)
    cohorts.should_show_no_restriction(same.name)

    cohorts.search(mixed.name)
    cohorts.should_show_mixed(mixed.name, "Country")


# @case cohort-management_TC_007
@pytest.mark.user
@pytest.mark.ui
def test_list_shows_the_predefined_cohort_of_a_country(page, cohort_list_sample):
    country = cohort_list_sample.country.name
    cohorts = CohortsManagementPage(page).navigate_to()

    cohorts.toggle_filter("Type", "Predefined")
    cohorts.toggle_filter("Country", country)

    cohorts.should_show_cohort(country, Type="Predefined", Country=country)


# @case cohort-management_TC_008
@pytest.mark.user
@pytest.mark.ui
def test_list_is_filtered_by_type(
    page, cohort_user, cohort_factory, cohort_list_sample
):
    # The own cohort is named after a predefined one, so one search finds both.
    predefined = cohort_list_sample.country.name
    custom = cohort_factory(
        [cohort_user.email], name=f"{predefined} {get_random_name()}"
    ).name
    cohorts = CohortsManagementPage(page).navigate_to()
    cohorts.search(predefined)

    cohorts.toggle_filter("Type", "Predefined")
    cohorts.should_list_only("Type", ["Predefined"])
    cohorts.should_show_cohort(predefined)
    cohorts.should_not_list(custom)

    cohorts.toggle_filter("Type", "Predefined", "Custom")
    cohorts.should_list_only("Type", ["Custom"])
    cohorts.should_show_cohort(custom)
    cohorts.should_not_list(predefined)

    cohorts.toggle_filter("Type", "Predefined")
    cohorts.should_show_cohort(predefined, Type="Predefined")
    cohorts.should_show_cohort(custom, Type="Custom")


# @case cohort-management_TC_008
@pytest.mark.user
@pytest.mark.ui
def test_list_is_filtered_by_two_countries_and_a_job_title(page, cohort_list_sample):
    sample = cohort_list_sample
    cohorts = CohortsManagementPage(page).navigate_to()

    cohorts.toggle_filter("Country", *sample.countries)
    cohorts.should_list_only("Country", sample.countries)
    cohorts.should_show_cohort(sample.country.name)
    cohorts.should_show_cohort(sample.other_country.name)

    cohorts.toggle_filter("Job title", sample.job_title)
    cohorts.should_list_only("Country", sample.countries)
    cohorts.should_list_only("Job title", [sample.job_title])
    cohorts.should_show_cohort(sample.with_job_title.name)


# @case cohort-management_TC_008
@pytest.mark.user
@pytest.mark.ui
def test_list_without_a_match_offers_a_new_cohort(page):
    cohorts = CohortsManagementPage(page).navigate_to()

    cohorts.search(get_random_name())

    cohorts.should_be_empty()


# ── Row menu ──────────────────────────────────────────────────────────────────


# @case cohort-management_TC_009
@pytest.mark.user
@pytest.mark.ui
def test_row_menu_and_edit_page_follow_the_cohort_type(
    page, cohort_user, cohort_factory, cohort_list_sample
):
    custom = cohort_factory([cohort_user.email])
    predefined = cohort_list_sample.country
    cohorts = CohortsManagementPage(page).navigate_to()

    cohorts.search(custom.name).open_row_menu(custom.name)
    cohorts.should_offer_actions(CUSTOM_COHORT_ACTIONS)
    cohorts.close_row_menu()

    cohorts.search(predefined.name).open_row_menu(predefined.name)
    cohorts.should_offer_actions(PREDEFINED_COHORT_ACTIONS)

    cohorts.open_address(cohort_address(predefined.id, "/edit"))
    cohorts.should_show_text(PREDEFINED_NOT_EDITABLE)

    details = CohortDetailsPage(page).open_overview(predefined.id)
    details.should_describe_members_as(MEMBERS_FOLLOW_ENRICHMENT)
    details.should_not_offer_editing()


# @case cohort-management_TC_010
@pytest.mark.user
@pytest.mark.ui
def test_custom_cohort_is_deleted_only_after_confirmation(
    page, cohort_utils, cohort_user, cohort_factory
):
    cohort = cohort_factory([cohort_user.email])
    cohorts = CohortsManagementPage(page).navigate_to()
    cohorts.search(cohort.name)

    cohorts.ask_to_delete(cohort.name).answer_delete("Cancel")
    cohorts.should_show_cohort(cohort.name)
    assert_that(cohort_utils.custom_ids_by_name(cohort.name), equal_to([cohort.id]))

    cohorts.ask_to_delete(cohort.name).answer_delete("Delete")
    cohorts.should_announce(f"Cohort {cohort.name} deleted successfully", "info")
    cohorts.should_not_list(cohort.name)
    assert_that(cohort_utils.custom_ids_by_name(cohort.name), empty())


# ── Assign models popup ───────────────────────────────────────────────────────


# @case cohort-management_TC_011
@pytest.mark.user
@pytest.mark.prod_regression
@pytest.mark.ui
def test_models_assigned_from_the_row_menu_survive_a_reload(
    page, cohort_utils, cohort_user, cohort_factory, cohort_model_choices
):
    first, second = cohort_model_choices["A"], cohort_model_choices["B"]
    cohort = cohort_factory([cohort_user.email])
    cohorts = CohortsManagementPage(page).navigate_to()

    popup = cohorts.search(cohort.name).assign_models(cohort.name)
    popup.should_have_ticked(False, first, second)
    popup.should_not_allow_saving()

    popup.set_ticked(True, first, second)
    popup.should_have_default(first)

    popup.choose_default(second)
    popup.save()
    cohorts.should_have_models_popup_open(cohort.name, is_open=False)
    cohorts.should_be_on_the_list()
    cohorts.should_show_models(cohort.name, [first.name, second.name])

    cohorts.navigate_to().search(cohort.name)
    popup = cohorts.assign_models(cohort.name)
    popup.should_have_ticked(True, first, second)
    popup.should_have_default(second)
    stored = cohort_utils.get(cohort.id)
    assert_that(stored.models, contains_inanyorder(first.name, second.name))
    assert_that(stored.default_model, equal_to(second.name))


# Apart from the test above, as creating an admin needs rights the production account lacks.
# @case cohort-management_TC_011
@pytest.mark.user
@pytest.mark.parametrize("acting_credentials", ["admin_user"], indirect=True)
@pytest.mark.ui
def test_another_admin_sees_the_assigned_models(
    page, cohort_user, cohort_factory, cohort_model_choices
):
    first, second = cohort_model_choices["A"], cohort_model_choices["B"]
    cohort = cohort_factory(
        [cohort_user.email], [first.name, second.name], default_model=second.name
    )
    cohorts = CohortsManagementPage(page).navigate_to()

    popup = cohorts.search(cohort.name).assign_models(cohort.name)

    popup.should_have_ticked(True, first, second)
    popup.should_have_default(second)


# @case cohort-management_TC_012
@pytest.mark.user
@pytest.mark.ui
def test_failed_save_of_models_keeps_the_previous_ones(
    page, cohort_utils, cohort_user, cohort_factory, cohort_model_choices
):
    stored, added = cohort_model_choices["A"], cohort_model_choices["B"]
    cohort = cohort_factory([cohort_user.email], [stored.name])
    cohorts = CohortsManagementPage(page).navigate_to()
    cohorts.serve_error(
        cohort_request(cohort.id, "/models"), SAVE_FAILURE, method="PUT"
    )

    popup = cohorts.search(cohort.name).assign_models(cohort.name)
    popup.should_have_ticked(True, stored)
    popup.set_ticked(True, added)
    popup.save()

    popup.should_show_error(SAVE_FAILURE.shown_as)
    cohorts.should_have_models_popup_open(cohort.name, is_open=True)
    kept = cohort_utils.get(cohort.id)
    assert_that(kept.models, equal_to([stored.name]))
    assert_that(kept.default_model, equal_to(stored.name))


# ── States shown with rewritten answers ───────────────────────────────────────


# @case cohort-management_TC_013
@pytest.mark.user
@pytest.mark.usefixtures("release_rewritten_answers")
@pytest.mark.ui
def test_creating_cohort_is_pending_and_has_limited_actions(
    page, cohort_user, cohort_factory
):
    cohort = cohort_factory([cohort_user.email])
    cohorts = CohortsManagementPage(page)
    cohorts.serve_cohort_as(cohort, status="Creating")
    cohorts.navigate_to().search(cohort.name)

    cohorts.should_show_cohort(cohort.name, Status="Creating", Members=PENDING)
    cohorts.should_show_attributes(cohort.name, PENDING)
    cohorts.open_row_menu(cohort.name)
    cohorts.should_offer_actions(
        CUSTOM_COHORT_ACTIONS, disabled=("Edit Cohort", "Assign models")
    )


# @case cohort-management_TC_013
@pytest.mark.user
@pytest.mark.usefixtures("release_rewritten_answers")
@pytest.mark.ui
def test_failed_cohort_shows_the_reason_and_can_only_be_viewed_or_deleted(
    page, cohort_user, cohort_factory
):
    cohort = cohort_factory([cohort_user.email])
    cohorts = CohortsManagementPage(page)
    cohorts.serve_cohort_as(
        cohort, status="Failed", failure_reason=CREATION_FAILURE_REASON
    )
    cohorts.navigate_to().search(cohort.name)

    # The reason is the second line of the status cell.
    cohorts.should_show_cohort(
        cohort.name, Status=f"Failed{CREATION_FAILURE_REASON}", Members=""
    )
    cohorts.open_row_menu(cohort.name)
    cohorts.should_offer_actions(FAILED_COHORT_ACTIONS)


# @case cohort-management_TC_015
@pytest.mark.user
@pytest.mark.ui
def test_list_recovers_from_a_load_error_with_retry(page, cohort_user, cohort_factory):
    cohort = cohort_factory([cohort_user.email])
    cohorts = CohortsManagementPage(page)
    cohorts.serve_error(COHORTS_REQUEST, LOAD_FAILURE)
    cohorts.navigate_to()
    cohorts.should_show_load_error(LIST_LOAD_ERROR, LOAD_FAILURE)
    cohorts.search(cohort.name)

    cohorts.let_through(COHORTS_REQUEST)
    cohorts.retry_loading(LIST_LOAD_ERROR)

    cohorts.should_show_no_load_error(LIST_LOAD_ERROR)
    cohorts.should_show_cohort(cohort.name)


# @case cohort-management_TC_015
@pytest.mark.user
@pytest.mark.ui
def test_details_recover_from_a_load_error_with_retry(
    page, cohort_user, cohort_factory
):
    cohort = cohort_factory([cohort_user.email])
    details = CohortDetailsPage(page)
    details.serve_error(cohort_request(cohort.id), LOAD_FAILURE)
    details.open_overview(cohort.id)
    details.should_show_load_error(DETAILS_LOAD_ERROR, LOAD_FAILURE)

    details.let_through(cohort_request(cohort.id))
    details.retry_loading(DETAILS_LOAD_ERROR)

    details.should_show_no_load_error(DETAILS_LOAD_ERROR)
    details.should_show_in_overview("Name", cohort.name)


# @case cohort-management_TC_016
@pytest.mark.user
@pytest.mark.usefixtures("release_rewritten_answers")
@pytest.mark.ui
def test_models_left_on_a_vanished_value_are_shown_and_cleared(page):
    orphan = OrphanedAssignment()
    cohorts = CohortsManagementPage(page)
    cohorts.serve_orphan(orphan)
    cohorts.navigate_to()
    cohorts.should_show_orphan(orphan)

    deleted = cohorts.clear_orphan(orphan)

    assert_that(deleted, ends_with(f"/v1/admin/cohorts/{orphan.id}/models"))
    cohorts.should_show_no_orphans()


# ── Access ────────────────────────────────────────────────────────────────────


# @case cohort-management_TC_017
@pytest.mark.user
@pytest.mark.parametrize(
    "acting_credentials",
    [
        "platform_user",
        pytest.param(
            "maintainer",
            marks=pytest.mark.xfail(
                strict=True,
                raises=failed_check_of(COHORTS_SIDEBAR_ITEM),
                reason="known bug: the sidebar offers Cohorts management to a maintainer who is not a platform admin",
            ),
        ),
    ],
    indirect=True,
)
@pytest.mark.ui
def test_sidebar_has_no_cohorts_entry_for_others_than_platform_admins(page):
    sidebar = SettingsSidebarPage(page).open_with_administration_expanded()

    sidebar.should_see_sidebar_item("Projects management")
    sidebar.should_not_see_sidebar_item(COHORTS_SIDEBAR_ITEM)


def _should_be_not_found(cohorts: CohortsManagementPage, title: str) -> None:
    """The open address shows the not-found page.

    The failure tells the page with the title, which opened instead, from a page that shows
    neither, such as a blank or a loading one.
    """
    try:
        cohorts.should_show_not_found_without(title)
    except AssertionError as error:
        cohorts.should_be_titled(title)
        raise AssertionError(f'"{title}" {OPENED_INSTEAD}') from error


# @case cohort-management_TC_017
@pytest.mark.user
@pytest.mark.parametrize(
    "address_of, title_of",
    [
        pytest.param(
            lambda cohort: COHORTS_PATH, lambda cohort: "Cohorts management", id="list"
        ),
        pytest.param(
            lambda cohort: f"{COHORTS_PATH}/new", lambda cohort: "New cohort", id="new"
        ),
        pytest.param(
            lambda cohort: cohort_address(cohort.id),
            lambda cohort: cohort.name,
            id="details",
        ),
    ],
)
@pytest.mark.parametrize(
    "acting_credentials",
    [
        "platform_user",
        pytest.param(
            "maintainer",
            marks=pytest.mark.xfail(
                strict=True,
                raises=failed_check_of(OPENED_INSTEAD),
                reason="known bug: the cohort pages open for a maintainer who is not a platform admin",
            ),
        ),
    ],
    indirect=True,
)
@pytest.mark.ui
def test_cohort_addresses_are_not_found_for_others_than_platform_admins(
    page, cohort_user, cohort_factory, address_of, title_of
):
    cohort = cohort_factory([cohort_user.email])
    cohorts = CohortsManagementPage(page)

    cohorts.open_address(address_of(cohort))

    _should_be_not_found(cohorts, title_of(cohort))


# @case cohort-management_TC_018
@pytest.mark.user
@pytest.mark.usefixtures("release_rewritten_answers")
@pytest.mark.ui
def test_cohorts_pages_are_gone_when_the_feature_is_off(page):
    cohorts = CohortsManagementPage(page)
    cohorts.serve_config_with_cohorts_off()

    sidebar = SettingsSidebarPage(page).open_with_administration_expanded()
    sidebar.should_see_sidebar_item("Customer Configuration")
    sidebar.should_not_see_sidebar_item(COHORTS_SIDEBAR_ITEM)

    cohorts.open_address(COHORTS_PATH)
    cohorts.should_show_not_found_without("Cohorts management")
