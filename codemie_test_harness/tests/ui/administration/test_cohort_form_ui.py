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

"""UI tests: the New cohort and Edit cohort pages.

Cohorts hold only fresh test users, except where nothing is sent to the platform. The users of
one country are used where the table must stay the same while other tests create users.
"""

import pytest
from hamcrest import assert_that, contains_inanyorder, empty, equal_to, greater_than

from codemie_test_harness.tests.ui.pageobject.administration.cohort_details_page import (
    CohortDetailsPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.cohort_form_page import (
    CohortFormPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.cohorts_management_page import (
    CohortsManagementPage,
)
from codemie_test_harness.tests.ui.test_data.cohorts_ui_test_data import (
    CREATION_FAILURE_REASON,
    DEFAULT_PAGE_SIZE,
    LEAVE_CREATE_MESSAGE,
    NAME_IN_USE_ERROR,
    NO_MEMBERS_TEXT,
    PAGE_SIZES,
)
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.cohort_utils import failed_check_of


# @case cohort-management_TC_001
@pytest.mark.user
@pytest.mark.prod_regression
@pytest.mark.ui
def test_cohort_is_created_from_ticked_users_and_becomes_ready(
    page, cohort_user, second_cohort_user, ui_cohort_names
):
    name = get_random_name()
    ui_cohort_names.append(name)
    form = CohortFormPage(page).navigate_to()

    form.enter_name(name)
    form.find_and_tick(cohort_user.email, second_cohort_user.email)
    form.should_count("2 selected")
    form.should_allow_creating(2, allowed=True)
    form.create(2)

    cohorts = CohortsManagementPage(page)
    cohorts.should_announce(f"Cohort {name} is being created", "info")
    cohorts.should_be_on_the_list()
    cohorts.should_announce(f'Cohort "{name}" is ready', "success")
    cohorts.search(name)
    cohorts.should_show_cohort(name, Status="", Type="Custom", Members="2")
    cohorts.should_show_no_restriction(name)


# @case cohort-management_TC_002
@pytest.mark.user
@pytest.mark.ui
def test_ticks_are_kept_across_pages_and_header_ticks_one_page(
    page, client, large_country
):
    first, second = (
        client.cohorts.list_users(
            country=[large_country], page=number, per_page=DEFAULT_PAGE_SIZE
        )
        .items[0]
        .email
        for number in (0, 1)
    )
    form = CohortFormPage(page).navigate_to()
    form.toggle_filter("Country", large_country)

    form.set_ticked(first, True)
    form.open_table_page(2)
    form.set_ticked(second, True)
    form.open_table_page(1)
    form.should_count("2 selected")
    form.should_be_ticked(first)

    form.set_ticked(first, False)
    form.should_count("1 selected")

    form.tick_page()
    form.should_count(f"{DEFAULT_PAGE_SIZE + 1} selected")
    form.open_table_page(2)
    form.should_have_ticked_rows(1)
    form.should_be_ticked(second)


# @case cohort-management_TC_003
@pytest.mark.user
@pytest.mark.ui
def test_user_table_is_filtered_by_several_values_and_cleared(page, user_filter_sample):
    sample = user_filter_sample
    form = CohortFormPage(page).navigate_to()

    form.toggle_filter("Country", *sample.countries)
    form.should_list_only("Country", sample.countries)
    form.should_show_total(sample.country_total)

    form.toggle_filter("Job title", sample.job_title)
    form.should_list_only("Country", sample.countries)
    form.should_list_only("Job title", [sample.job_title])
    form.should_show_total(sample.country_and_job_title_total)

    everyone = form.clear_filters()
    form.should_have_empty_filters("Country", "Job title", "Primary skill")
    form.should_show_total(everyone)
    assert_that(
        everyone,
        greater_than(sample.country_total),
        "Clear All must bring back the users of the other countries",
    )


# @case cohort-management_TC_003
@pytest.mark.user
@pytest.mark.ui
def test_user_without_enrichment_data_is_found_with_empty_attributes(page, cohort_user):
    form = CohortFormPage(page).navigate_to()

    form.search(cohort_user.email)

    form.should_show_user_without_attributes(cohort_user.email)


# @case cohort-management_TC_003
@pytest.mark.user
@pytest.mark.ui
def test_user_table_page_size_is_chosen_from_the_offered_ones(page):
    form = CohortFormPage(page).navigate_to()

    form.should_offer_page_sizes(PAGE_SIZES)
    form.choose_page_size(10)

    form.should_have_rows(10)


# @case cohort-management_TC_004
@pytest.mark.user
@pytest.mark.ui
def test_select_all_sends_filters_and_exceptions_instead_of_users(
    page, client, cohort_user, large_country
):
    name = get_random_name()
    listed = client.cohorts.list_users(
        country=[large_country], per_page=DEFAULT_PAGE_SIZE
    )
    matching, exception = listed.total, listed.items[0].email
    form = CohortFormPage(page).navigate_to()
    form.enter_name(name)
    form.find_and_tick(cohort_user.email)
    form.search("")
    form.toggle_filter("Country", large_country)

    form.tick_page()
    form.select_all(matching)
    form.should_count(f"{matching + 1:,} selected")

    form.set_ticked(exception, False)
    form.should_count(f"{matching:,} selected")
    body = form.create_without_sending(matching)
    assert_that(
        body,
        equal_to(
            {
                "name": name,
                "filters": {"country": [large_country]},
                "exceptions": [exception],
                "chosen_ids": [cohort_user.email],
            }
        ),
        "the request must describe the group, not list its users",
    )


# @case cohort-management_TC_004
@pytest.mark.user
@pytest.mark.ui
def test_changed_filter_ends_select_all_and_keeps_ticked_users(
    page, client, cohort_user, user_filter_sample
):
    country, other_country = user_filter_sample.countries
    matching = client.cohorts.list_users(country=[country], per_page=1).total
    form = CohortFormPage(page).navigate_to()
    form.find_and_tick(cohort_user.email)
    form.search("")
    form.toggle_filter("Country", country)
    form.tick_page()
    form.select_all(matching)
    form.should_count(f"{matching + 1:,} selected")

    form.toggle_filter("Country", other_country)

    # The page ticked with the header checkbox counts as ticked by hand: useCohortSelection.ts
    # drops only the select-all group and keeps every ticked user.
    form.should_count(f"{DEFAULT_PAGE_SIZE + 1} selected")
    # The user has no country, so no Country filter lists them.
    form.clear_filters()
    form.search(cohort_user.email)
    form.should_be_ticked(cohort_user.email)


# @case cohort-management_TC_005
@pytest.mark.user
@pytest.mark.ui
def test_create_is_disabled_without_a_name_or_users(page, cohort_user):
    form = CohortFormPage(page).navigate_to()

    form.find_and_tick(cohort_user.email)
    form.should_have_name("")
    form.should_allow_creating(1, allowed=False)

    form.enter_name(get_random_name())
    form.should_allow_creating(1, allowed=True)

    form.set_ticked(cohort_user.email, False)
    form.should_allow_creating(0, allowed=False)


# @case cohort-management_TC_005
@pytest.mark.user
@pytest.mark.ui
def test_create_with_a_taken_name_shows_an_error_and_keeps_the_form(
    page, cohort_utils, cohort_user, cohort_factory, ui_cohort_names
):
    taken = cohort_factory([cohort_user.email])
    name = taken.name.upper()
    ui_cohort_names.append(name)
    form = CohortFormPage(page).navigate_to()
    form.enter_name(name)
    form.find_and_tick(cohort_user.email)

    form.create(1)

    form.should_show_text(NAME_IN_USE_ERROR)
    form.should_have_name(name)
    form.should_count("1 selected")
    assert_that(
        cohort_utils.custom_ids_by_name(name),
        equal_to([taken.id]),
        "no second cohort with the name must be created",
    )


def _open_form_from_the_list(page) -> CohortFormPage:
    return CohortsManagementPage(page).navigate_to().start_new_cohort()


def _open_form_by_address(page) -> CohortFormPage:
    return CohortFormPage(page).navigate_to()


# @case cohort-management_TC_006
@pytest.mark.user
@pytest.mark.parametrize(
    "open_form",
    [
        pytest.param(_open_form_from_the_list, id="opened_from_the_list"),
        pytest.param(
            _open_form_by_address,
            id="opened_by_address",
            marks=pytest.mark.xfail(
                strict=True,
                raises=failed_check_of("Unsaved changes"),
                reason="known bug: a changed cohort form opened by its address is left "
                "without the 'Unsaved changes' dialog",
            ),
        ),
    ],
)
@pytest.mark.ui
def test_leaving_a_changed_form_asks_for_confirmation(
    page, cohort_utils, ui_cohort_names, open_form
):
    name = get_random_name()
    ui_cohort_names.append(name)
    form = open_form(page)
    form.enter_name(name)

    form.cancel(LEAVE_CREATE_MESSAGE)
    form.answer_leaving("Cancel")
    form.should_be_titled("New cohort")
    form.should_have_name(name)

    form.cancel(LEAVE_CREATE_MESSAGE)
    form.answer_leaving("Discard changes")
    form.should_be_on_the_list()
    assert_that(cohort_utils.custom_ids_by_name(name), empty())


# @case cohort-management_TC_014
@pytest.mark.user
@pytest.mark.ui
def test_failed_creation_is_announced_with_its_reason(page, cohort_user):
    name = get_random_name()
    form = CohortFormPage(page).navigate_to()
    form.serve_failed_creation(name, CREATION_FAILURE_REASON)
    form.enter_name(name)
    form.find_and_tick(cohort_user.email)

    form.create(1)

    form.should_announce(
        f'Cohort "{name}" could not be created: {CREATION_FAILURE_REASON}', "error"
    )


# @case cohort-management_TC_022
@pytest.mark.user
@pytest.mark.ui
def test_edit_renames_and_changes_members_in_one_save(
    page,
    cohort_user,
    second_cohort_user,
    third_cohort_user,
    cohort_models,
    cohort_factory,
):
    models = [cohort_models["A"], cohort_models["B"]]
    cohort = cohort_factory([cohort_user.email, second_cohort_user.email], models)
    new_name = get_random_name()
    cohorts = CohortsManagementPage(page).navigate_to()
    form = cohorts.search(cohort.name).edit(cohort.name)

    form.should_start_with_ticked([cohort_user.email, second_cohort_user.email])
    form.should_count("2 selected")
    form.should_not_allow_saving()

    form.enter_name(new_name)
    form.set_ticked(cohort_user.email, False)
    form.find_and_tick(third_cohort_user.email)
    form.should_count("2 selected (1 added, 1 removed)")
    form.save()

    cohorts.should_announce(f'Cohort "{new_name}" was updated', "success")
    cohorts.should_be_on_the_list()
    cohorts.search(new_name)
    cohorts.should_show_cohort(new_name, Status="", Type="Custom", Members="2")
    cohorts.should_show_models(new_name, models)

    details = CohortDetailsPage(page).open_members(cohort.id)
    details.should_list_members([second_cohort_user.email, third_cohort_user.email])


# @case cohort-management_TC_023
@pytest.mark.user
@pytest.mark.ui
def test_edit_is_not_saved_without_a_name_or_members_or_with_a_taken_name(
    page, cohort_utils, cohort_user, second_cohort_user, cohort_factory
):
    cohort = cohort_factory([cohort_user.email])
    other = cohort_factory([cohort_user.email])
    cohorts = CohortsManagementPage(page).navigate_to()
    form = cohorts.search(cohort.name).edit(cohort.name)
    form.should_start_with_ticked([cohort_user.email])

    form.enter_name("")
    form.should_not_allow_saving()

    form.enter_name(cohort.name)
    form.set_ticked(cohort_user.email, False)
    form.should_show_text(NO_MEMBERS_TEXT)
    form.should_not_allow_saving()

    form.find_and_tick(second_cohort_user.email)
    form.enter_name(other.name)
    form.save()
    form.should_show_text(NAME_IN_USE_ERROR)
    form.should_have_name(other.name)
    form.should_count("1 selected (1 added, 1 removed)")
    assert_that(
        [member.email for member in cohort_utils.list_all_members(cohort.id)],
        contains_inanyorder(cohort_user.email),
        "a refused save must not change the members",
    )
    assert_that(cohort_utils.get(cohort.id).name, equal_to(cohort.name))
