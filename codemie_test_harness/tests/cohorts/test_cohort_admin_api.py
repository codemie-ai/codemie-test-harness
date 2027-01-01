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

"""API tests for cohort administration: choosing users, creating, listing, editing and deleting
cohorts, and assigning models to them.

Tests that only read, or send requests the platform must refuse, share one cohort of fresh
users per module. A cohort built from Enrichment filters may hold real people, so it never
gets models.
"""

import pytest
from codemie_sdk.models.cohort import CohortStatus, CohortType
from hamcrest import (
    all_of,
    assert_that,
    contains_inanyorder,
    contains_string,
    empty,
    equal_to,
    only_contains,
    greater_than,
    greater_than_or_equal_to,
    has_entry,
    has_item,
    has_length,
    has_properties,
    is_,
    is_in,
    none,
    not_,
    not_none,
    starts_with,
)
from requests import HTTPError

from codemie_test_harness.tests.test_data.cohort_test_data import (
    COHORT_ROUTES,
    HALF_OF_MAX_SELECTION,
    INVALID_COHORT_MESSAGE,
    INVALID_COHORTS,
    INVALID_MODELS,
    INVALID_MODELS_MESSAGE,
    PREDEFINED_WRITES,
    TOO_MANY_ENTRIES_DETAILS,
    UNKNOWN_USERS_DETAILS,
    UNSUPPORTED_ATTRIBUTE_MESSAGE,
    made_up_emails,
)
from codemie_test_harness.tests.test_data.llm_model_status_test_data import (
    unknown_model_name,
)
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.cohort_utils import (
    COHORT_ATTRIBUTES,
    COHORT_PAGE_SIZE,
    MIXED,
    CohortUtils,
    refusal_of,
)


# ── Users to choose from ──────────────────────────────────────────────────────


# @case cohort-management_TC_025
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize(
    "paging, page_size",
    [({}, 20), ({"per_page": 1}, 1), ({"per_page": 100}, 100)],
    ids=["default", "smallest", "largest"],
)
def test_user_list_returns_at_most_a_page_with_the_whole_total(
    client, enriched_users, paging, page_size
):
    # A country filter keeps the total steady: users other tests create have no country.
    countries = sorted({user.country for user in enriched_users})
    whole = client.cohorts.list_users(country=countries).total

    listed = client.cohorts.list_users(country=countries, **paging)

    assert_that(listed.items, has_length(min(page_size, whole)))
    assert_that(
        listed.total, equal_to(whole), "the page size must not change the total"
    )


# @case cohort-management_TC_025
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize("per_page", [0, 101], ids=["zero", "above_the_largest"])
def test_user_list_refuses_a_page_size_out_of_range(client, per_page):
    with pytest.raises(HTTPError) as exc_info:
        client.cohorts.list_users(per_page=per_page)

    assert_that(exc_info.value.response.status_code, equal_to(422))


# @case cohort-management_TC_025
@pytest.mark.user
@pytest.mark.api
def test_user_filters_accept_any_value_and_require_every_attribute(
    client, enriched_users
):
    first = next(user for user in enriched_users if user.job_title)
    other = next(user for user in enriched_users if user.country != first.country)
    countries = [first.country, other.country]

    by_country = client.cohorts.list_users(country=countries, per_page=100)
    by_both = client.cohorts.list_users(
        country=countries, job_title=[first.job_title], per_page=100
    )
    each_alone = [client.cohorts.list_users(country=[c]).total for c in countries]

    assert_that(
        by_country.total,
        equal_to(sum(each_alone)),
        "users of either country must be listed",
    )
    assert_that(
        by_country.items, only_contains(has_properties(country=is_in(countries)))
    )
    assert_that(by_both.total, greater_than(0))
    assert_that(
        by_both.items,
        only_contains(
            has_properties(country=is_in(countries), job_title=first.job_title)
        ),
        "a second attribute must narrow the list",
    )


# @case cohort-management_TC_025
@pytest.mark.user
@pytest.mark.api
def test_user_search_by_email_finds_one_user(client, cohort_user):
    found = client.cohorts.list_users(q=cohort_user.email)

    assert_that(found.total, equal_to(1))
    assert_that([user.email for user in found.items], equal_to([cohort_user.email]))


# @case cohort-management_TC_025
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize("attribute", ["country", "job_title", "primary_skill"])
def test_filter_value_search_returns_only_values_containing_the_text(client, attribute):
    sample = client.cohorts.list_values(attribute).values[0]
    text = sample[:4].upper()

    found = client.cohorts.list_values(attribute, q=text).values

    assert_that(found, has_item(sample))
    assert_that(
        [value.upper() for value in found], only_contains(contains_string(text))
    )


# @case cohort-management_TC_025
@pytest.mark.user
@pytest.mark.api
def test_filter_values_of_an_unsupported_attribute_are_refused(client):
    with pytest.raises(HTTPError) as exc_info:
        client.cohorts.list_values("city")

    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(refusal.message, equal_to(UNSUPPORTED_ATTRIBUTE_MESSAGE))


# @case cohort-management_TC_026
@pytest.mark.user
@pytest.mark.api
def test_user_without_enrichment_data_is_listed_with_empty_attributes(
    client, cohort_user
):
    every_country = client.cohorts.list_values("country").values

    unfiltered = client.cohorts.list_users(q=cohort_user.email)
    filtered = client.cohorts.list_users(q=cohort_user.email, country=every_country)

    assert_that(unfiltered.items, has_length(1))
    assert_that(
        unfiltered.items[0],
        has_properties(
            email=cohort_user.email,
            country=none(),
            job_title=none(),
            primary_skill=none(),
            job_title_group=none(),
        ),
    )
    assert_that(
        filtered.total, equal_to(0), "a filter must leave out a user without the value"
    )


# ── Creating ──────────────────────────────────────────────────────────────────


# @case cohort-management_TC_027
@pytest.mark.user
@pytest.mark.api
def test_cohort_members_are_the_filtered_users_minus_exceptions_plus_chosen(
    client, cohort_user, cohort_utils, cohort_factory
):
    chosen_filter = cohort_utils.small_filter().as_filter
    matching = client.cohorts.list_users(
        per_page=COHORT_PAGE_SIZE, **chosen_filter
    ).items
    exception, *kept = [user.email.lower() for user in matching]

    created = cohort_factory.track(
        cohort_utils.send_create(
            filters=chosen_filter, exceptions=[exception], chosen=[cohort_user.email]
        )
    )
    ready = cohort_utils.wait_until_ready(created.id)

    assert_that(created.status, equal_to(CohortStatus.CREATING.value))
    members = [member.email for member in cohort_utils.list_all_members(created.id)]
    assert_that(members, contains_inanyorder(*kept, cohort_user.email))
    assert_that(ready.member_count, equal_to(len(members)))


# @case cohort-management_TC_028
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize("row", INVALID_COHORTS.values(), ids=INVALID_COHORTS.keys())
def test_invalid_cohort_is_refused_and_not_stored(
    client, cohort_utils, shared_cohort, cohort_user, cohort_factory, row
):
    country = client.cohorts.list_values("country").values[0]
    name = row.name(shared_cohort.name, country)
    before = cohort_utils.custom_ids_by_name(name)

    with pytest.raises(HTTPError) as exc_info:
        # Tracked, so a cohort the platform wrongly accepts is deleted.
        cohort_factory.track(
            cohort_utils.send_create(
                name=name, chosen=[cohort_user.email] * int(row.has_member)
            )
        )

    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(row.status))
    assert_that(refusal.message, equal_to(row.message))
    assert_that(refusal.details, contains_string(row.details))
    assert_that(
        cohort_utils.custom_ids_by_name(name),
        equal_to(before),
        "a refused cohort must not be stored",
    )


# @case cohort-management_TC_029
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize(
    "chosen_count, details",
    [
        pytest.param(
            HALF_OF_MAX_SELECTION + 1, TOO_MANY_ENTRIES_DETAILS, id="above_the_limit"
        ),
        # At the limit the size is accepted, so the made-up e-mails are what is refused.
        pytest.param(HALF_OF_MAX_SELECTION, UNKNOWN_USERS_DETAILS, id="at_the_limit"),
    ],
)
def test_selection_size_is_limited(cohort_utils, cohort_factory, chosen_count, details):
    name = get_random_name()

    with pytest.raises(HTTPError) as exc_info:
        cohort_factory.track(
            cohort_utils.send_create(
                name=name,
                exceptions=made_up_emails(HALF_OF_MAX_SELECTION),
                chosen=made_up_emails(chosen_count),
            )
        )

    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(refusal.message, equal_to(INVALID_COHORT_MESSAGE))
    assert_that(refusal.details, starts_with(details))
    assert_that(cohort_utils.custom_ids_by_name(name), empty())


# ── Listing ───────────────────────────────────────────────────────────────────


# @case cohort-management_TC_030
@pytest.mark.user
@pytest.mark.api
def test_cohort_search_ignores_case_and_returns_every_field(
    client, shared_cohort, cohort_models
):
    listed = client.cohorts.list(q=shared_cohort.name.swapcase())

    assert_that(listed.total, equal_to(1))
    assert_that(
        listed.items[0],
        has_properties(
            id=shared_cohort.id,
            name=shared_cohort.name,
            type=CohortType.CUSTOM.value,
            status=CohortStatus.READY.value,
            member_count=3,
            models=contains_inanyorder(cohort_models["A"], cohort_models["B"]),
            default_model=cohort_models["B"],
            attributes=equal_to(dict.fromkeys(COHORT_ATTRIBUTES)),
        ),
    )


# @case cohort-management_TC_030
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize("cohort_type", [t.value for t in CohortType])
def test_cohort_list_is_filtered_by_type(client, shared_cohort, cohort_type):
    listed = client.cohorts.list(type=cohort_type, per_page=COHORT_PAGE_SIZE)

    assert_that(listed.items, not_(empty()))
    assert_that(listed.items, only_contains(has_properties(type=cohort_type)))


# @case cohort-management_TC_030
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize("attribute", COHORT_ATTRIBUTES)
def test_cohort_list_is_filtered_by_any_of_two_values(client, cohort_utils, attribute):
    values = client.cohorts.list_values(attribute).values[:2]

    found = cohort_utils.list_all(**{attribute: values})

    assert_that(
        [cohort.attributes[attribute] for cohort in found],
        only_contains(is_in(values)),
        "every listed cohort must hold one of the values",
    )
    assert_that(
        {cohort.attributes[attribute] for cohort in found},
        equal_to(set(values)),
        "cohorts of both values must be listed",
    )


# @case cohort-management_TC_030
@pytest.mark.user
@pytest.mark.api
def test_cohort_list_filters_by_two_attributes_together(
    cohort_utils, predefined_cohorts
):
    sample = next(
        cohort
        for cohort in predefined_cohorts
        if not {None, "", MIXED}
        & {cohort.attributes["country"], cohort.attributes["job_title"]}
    )
    country, job_title = sample.attributes["country"], sample.attributes["job_title"]

    found = cohort_utils.list_all(country=[country], job_title=[job_title])

    assert_that([cohort.id for cohort in found], has_item(sample.id))
    assert_that(
        [cohort.attributes for cohort in found],
        only_contains(
            all_of(has_entry("country", country), has_entry("job_title", job_title))
        ),
    )


# @case cohort-management_TC_030
@pytest.mark.user
@pytest.mark.api
def test_mixed_cohort_is_not_returned_for_a_value_some_members_hold(
    cohort_utils, predefined_cohorts
):
    mixed = next(
        cohort
        for cohort in predefined_cohorts
        if cohort.attributes["country"] == MIXED and cohort.mixed_values.get("country")
    )
    value = mixed.mixed_values["country"][0]

    found = cohort_utils.list_all(country=[value])

    assert_that(found, not_(empty()), f"the cohort of {value} itself must be listed")
    assert_that([cohort.id for cohort in found], not_(has_item(mixed.id)))


# @case cohort-management_TC_030
@pytest.mark.user
@pytest.mark.api
def test_cohort_page_size_does_not_change_the_total(client, predefined_cohorts):
    # Predefined cohorts only: other tests add and delete custom ones.
    listed = client.cohorts.list(type=CohortType.PREDEFINED.value, per_page=1)

    assert_that(listed.items, has_length(1))
    assert_that(listed.total, equal_to(len(predefined_cohorts)))


# ── Predefined cohorts ────────────────────────────────────────────────────────


# @case cohort-management_TC_031
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize("attribute", COHORT_ATTRIBUTES)
def test_predefined_cohort_exists_for_an_enrichment_value(
    client, cohort_utils, attribute
):
    value = client.cohorts.list_values(attribute).values[0]

    cohort = cohort_utils.predefined_cohort(attribute, value)

    assert_that(cohort, is_(not_none()), f"a predefined cohort of {value} must exist")
    assert_that(cohort.member_count, greater_than_or_equal_to(1))
    members = client.cohorts.list_members(cohort.id, per_page=COHORT_PAGE_SIZE)
    assert_that(members.total, equal_to(cohort.member_count))
    assert_that(members.items, not_(empty()))
    assert_that(members.items, only_contains(has_properties({attribute: value})))


# @case cohort-management_TC_032
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize(
    "row", PREDEFINED_WRITES.values(), ids=PREDEFINED_WRITES.keys()
)
def test_predefined_cohort_cannot_be_changed(client, predefined_cohorts, row):
    before = client.cohorts.get(predefined_cohorts[0].id)

    with pytest.raises(HTTPError) as exc_info:
        row.call(client, before.id, before.name)

    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(refusal.message, equal_to(row.message))
    assert_that(refusal.details, equal_to(row.details))
    assert_that(client.cohorts.get(before.id), equal_to(before), "it must not change")


# ── Members ───────────────────────────────────────────────────────────────────


# @case cohort-management_TC_033
@pytest.mark.user
@pytest.mark.api
def test_cohort_members_are_paged(
    client, shared_cohort, cohort_user, second_cohort_user, third_cohort_user
):
    first = client.cohorts.list_members(shared_cohort.id, page=0, per_page=2)
    second = client.cohorts.list_members(shared_cohort.id, page=1, per_page=2)

    assert_that(first.items, has_length(2))
    assert_that(second.items, has_length(1))
    assert_that([first.total, second.total], equal_to([3, 3]))
    assert_that(
        [member.email for member in first.items + second.items],
        contains_inanyorder(
            cohort_user.email, second_cohort_user.email, third_cohort_user.email
        ),
        "the pages together must hold each member once",
    )


# @case cohort-management_TC_033
@pytest.mark.user
@pytest.mark.api
def test_cohort_member_search_finds_one_member(
    client, shared_cohort, second_cohort_user
):
    found = client.cohorts.list_members(shared_cohort.id, q=second_cohort_user.email)

    assert_that(found.total, equal_to(1))
    assert_that(
        [member.email for member in found.items], equal_to([second_cohort_user.email])
    )


# ── Models of a cohort ────────────────────────────────────────────────────────


# @case cohort-management_TC_034
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize("row", INVALID_MODELS.values(), ids=INVALID_MODELS.keys())
def test_invalid_model_assignment_is_refused_and_keeps_the_previous_one(
    cohort_utils, shared_cohort, cohort_models, cli_only_model, row
):
    named = {
        **cohort_models,
        "cli_only": cli_only_model,
        "unknown": unknown_model_name(),
    }

    with pytest.raises(HTTPError) as exc_info:
        cohort_utils.set_models(
            shared_cohort.id,
            [named[model] for model in row.models],
            named.get(row.default),
        )

    refusal = refusal_of(exc_info.value)
    assert_that(refusal.status, equal_to(400))
    assert_that(refusal.message, equal_to(INVALID_MODELS_MESSAGE))
    assert_that(refusal.details, equal_to(row.details.format(**named)))
    assert_that(
        cohort_utils.get(shared_cohort.id),
        has_properties(
            models=shared_cohort.models, default_model=shared_cohort.default_model
        ),
        "the previous models must stay",
    )


# ── Access ────────────────────────────────────────────────────────────────────


# @case cohort-management_TC_037
@pytest.mark.prod_regression
@pytest.mark.user
@pytest.mark.api
@pytest.mark.parametrize("call", COHORT_ROUTES.values(), ids=COHORT_ROUTES.keys())
def test_regular_user_is_refused_on_every_cohort_route(
    client, shared_cohort, cohort_user, call
):
    before = client.cohorts.get(shared_cohort.id)

    with pytest.raises(HTTPError) as exc_info:
        call(cohort_user.client, shared_cohort)

    assert_that(exc_info.value.response.status_code, equal_to(403))
    assert_that(
        client.cohorts.get(shared_cohort.id), equal_to(before), "it must not change"
    )


# @case cohort-management_TC_038
@pytest.mark.user
@pytest.mark.api
def test_maintainer_can_use_the_cohort_routes(
    cohort_user, maintainer_client, cohort_utils, cohort_factory
):
    maintainer = CohortUtils(maintainer_client)

    cohorts = maintainer_client.cohorts.list()
    users = maintainer_client.cohorts.list_users()
    created = cohort_factory.track(maintainer.send_create(chosen=[cohort_user.email]))
    maintainer.delete(created.id)

    assert_that(cohorts.total, greater_than(0))
    assert_that(users.total, greater_than(0))
    assert_that(created.status, equal_to(CohortStatus.CREATING.value))
    with pytest.raises(HTTPError) as exc_info:
        cohort_utils.get(created.id)
    assert_that(
        exc_info.value.response.status_code, equal_to(404), "the cohort must be deleted"
    )


# @case cohort-management_TC_039
@pytest.mark.user
@pytest.mark.api
def test_cohorts_of_one_user_are_listed_with_their_models(
    client, platform_user, cohort_models, cohort_factory
):
    before = client.cohorts.list_for_user(platform_user.email)
    limited = cohort_factory(
        [platform_user.email],
        models=[cohort_models["A"], cohort_models["B"]],
        default_model=cohort_models["B"],
    )
    unlimited = cohort_factory([platform_user.email])

    after = client.cohorts.list_for_user(platform_user.email)

    assert_that(before.items, empty(), "a fresh user must be in no cohort")
    assert_that(
        after.items,
        contains_inanyorder(
            has_properties(
                id=limited.id,
                name=limited.name,
                models=limited.models,
                default_model=cohort_models["B"],
            ),
            has_properties(id=unlimited.id, models=none(), default_model=none()),
        ),
    )
