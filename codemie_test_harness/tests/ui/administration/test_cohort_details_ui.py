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

"""UI tests: the Overview, Members and Models tabs of a cohort of fresh test users."""

import pytest
from hamcrest import assert_that, contains_inanyorder, equal_to, none

from codemie_test_harness.tests.ui.pageobject.administration.cohort_details_page import (
    CohortDetailsPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.cohorts_management_page import (
    CohortsManagementPage,
)
from codemie_test_harness.tests.ui.test_data.cohorts_ui_test_data import (
    ATTRIBUTE_COLUMNS,
    EMPTY_MODELS_ERROR,
    MODEL_RULES,
    NO_VALUE,
    PAGE_SIZES,
)
from codemie_test_harness.tests.utils.base_utils import get_random_name


# @case cohort-management_TC_019
@pytest.mark.user
@pytest.mark.ui
def test_overview_shows_the_cohort_and_the_rules_for_models(
    page, cohort_user, second_cohort_user, cohort_factory
):
    cohort = cohort_factory([cohort_user.email, second_cohort_user.email])
    cohorts = CohortsManagementPage(page).navigate_to()

    details = cohorts.search(cohort.name).open_by_name_link(cohort.name)
    details.should_be_open(cohort.id, cohort.name)

    cohorts.navigate_to().search(cohort.name)
    details = cohorts.view(cohort.name)
    details.should_be_open(cohort.id, cohort.name)

    details.should_show_in_overview("Type", "Custom")
    details.should_show_in_overview("Members", "2")
    details.should_show_attributes_in_overview(ATTRIBUTE_COLUMNS, NO_VALUE)
    details.should_show_rules(MODEL_RULES)


# @case cohort-management_TC_020
@pytest.mark.user
@pytest.mark.ui
def test_members_tab_lists_and_searches_the_members(
    page, cohort_user, second_cohort_user, cohort_factory
):
    members = [cohort_user.email, second_cohort_user.email]
    cohort = cohort_factory(members)
    details = CohortDetailsPage(page).open_members(cohort.id)

    details.should_list_members(members)
    details.should_show_text("2 cohort members")
    details.should_be_read_only()

    details.search(cohort_user.email)
    details.should_list_members([cohort_user.email])
    details.should_show_text("2 cohort members · 1 match")

    details.search(get_random_name())
    details.should_show_text("No members match the search.")


# @case cohort-management_TC_020
@pytest.mark.user
@pytest.mark.usefixtures("release_rewritten_answers")
@pytest.mark.ui
def test_members_tab_offers_the_page_sizes(page, cohort_user, cohort_factory):
    cohort = cohort_factory([cohort_user.email])
    details = CohortDetailsPage(page)
    # The pager shows only from a second page on, and a page holds 50 members.
    details.serve_members_total(cohort.id, 51)
    details.open_members(cohort.id)

    details.should_offer_page_sizes(PAGE_SIZES)


# @case cohort-management_TC_021
@pytest.mark.user
@pytest.mark.ui
def test_models_tab_saves_a_changed_list_and_default(
    page, cohort_utils, cohort_user, cohort_factory, cohort_model_choices
):
    removed, kept, added = (cohort_model_choices[letter] for letter in "ABC")
    cohort = cohort_factory([cohort_user.email], [removed.name, kept.name])
    details = CohortDetailsPage(page).open_models(cohort.id)

    models = details.edit_models()
    models.should_have_ticked(True, removed, kept)
    models.set_ticked(False, removed)
    models.set_ticked(True, added)
    models.choose_default(added)
    models.save()
    details.should_have_models_saved(2)

    details.open_models(cohort.id)
    details.models.should_have_ticked(True, kept, added)
    details.models.should_have_ticked(False, removed)
    details.models.should_have_default(added)
    stored = cohort_utils.get(cohort.id)
    assert_that(stored.models, contains_inanyorder(kept.name, added.name))
    assert_that(stored.default_model, equal_to(added.name))


# @case cohort-management_TC_021
@pytest.mark.user
@pytest.mark.ui
def test_models_tab_refuses_to_save_an_empty_list(
    page, cohort_utils, cohort_user, cohort_factory, cohort_model_choices
):
    first, second = cohort_model_choices["A"], cohort_model_choices["B"]
    cohort = cohort_factory([cohort_user.email], [first.name, second.name])
    models = CohortDetailsPage(page).open_models(cohort.id).edit_models()

    models.set_ticked(False, first, second)
    models.save()

    models.should_show_error(EMPTY_MODELS_ERROR)
    assert_that(
        cohort_utils.get(cohort.id).models,
        contains_inanyorder(first.name, second.name),
        "a refused save must keep the models",
    )


# @case cohort-management_TC_021
@pytest.mark.user
@pytest.mark.ui
def test_cleared_models_leave_the_cohort_without_a_restriction(
    page, cohort_utils, cohort_user, cohort_factory, cohort_models
):
    cohort = cohort_factory(
        [cohort_user.email], [cohort_models["A"], cohort_models["B"]]
    )
    details = CohortDetailsPage(page).open_models(cohort.id)

    details.clear_models(cohort.name)

    details.should_have_no_restriction()
    cohorts = CohortsManagementPage(page).navigate_to()
    cohorts.search(cohort.name).should_show_no_restriction(cohort.name)
    assert_that(cohort_utils.get(cohort.id).models, none())
