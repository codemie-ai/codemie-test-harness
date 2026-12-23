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

"""Scheduler list visibility between project members and by scope view.

A plain project member listing schedulers without an ownerType filter must see the
project's shared rows and their own personal rows, never the personal rows of another
member of the same project.

``ownerType`` selects a scope view (``all``, ``user`` or ``project``, any case) and every
row states its ``scope``. Grounding: backend src/codemie/rest_api/routers/schedulers.py:77
(list) and :52 (filter options), src/codemie/service/settings/scheduler_settings_service.py:562
(``scope`` on every row), :587 (``ownerType`` is case-insensitive), :589 (an unknown value
matches nothing), :592 (User view: only the caller's own USER rows, also for an admin or
maintainer), :594 (All view: own USER rows plus PROJECT rows of administered projects, every
PROJECT row for an admin or maintainer), :595 (Project view), :602 (a caller who administers
no project gets no PROJECT rows) and :923 (filter options come from the schedulers visible
in the scope).
"""

import pytest
from hamcrest import assert_that, equal_to, has_item, not_

from codemie_sdk.models.integration import CredentialTypes, IntegrationType

from codemie_test_harness.tests.test_data.scheduler_list_test_data import (
    MEMBER_LIST_VIEW_IDS,
    MEMBER_LIST_VIEWS,
    PROJECT_ADMIN_FILTER_OPTION_VIEW_IDS,
    PROJECT_ADMIN_FILTER_OPTION_VIEWS,
    PROJECT_ADMIN_LIST_VIEW_IDS,
    PROJECT_ADMIN_LIST_VIEWS,
    SCOPE_PROJECT,
    SCOPE_USER,
    scheduler_credential_values,
)
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.env_resolver import EnvironmentResolver
from codemie_test_harness.tests.utils.integration_utils import IntegrationUtils
from codemie_test_harness.tests.utils.scheduler_utils import SchedulerUtils

# Largest page the list accepts; the project holds two personal rows, so one page is enough.
LIST_PAGE_SIZE = 100


@pytest.fixture
def project_assistant(assistant_factory, shared_project):
    """Assistant in the shared project; a scheduler's assistant must belong to its project."""
    return assistant_factory.create(project_name=shared_project.name)


@pytest.mark.scheduler
@pytest.mark.api
@pytest.mark.skipif(
    EnvironmentResolver.is_sandbox(),
    reason="Scheduler is disabled on sandbox environments",
)
def test_scheduler_list_hides_other_members_personal_schedulers(
    platform_user,
    second_platform_user,
    shared_project,
    project_assistant,
    scoped_integrations,
):
    # @case scheduler-list-hides-other-members_TC_001
    own_scheduler = scoped_integrations.create(
        IntegrationUtils(platform_user.client),
        IntegrationType.USER,
        shared_project.name,
        get_random_name(),
        credential_type=CredentialTypes.SCHEDULER,
        credential_values=scheduler_credential_values(
            project_assistant.id, "Own personal scheduler"
        ),
    )
    other_scheduler = scoped_integrations.create(
        IntegrationUtils(second_platform_user.client),
        IntegrationType.USER,
        shared_project.name,
        get_random_name(),
        credential_type=CredentialTypes.SCHEDULER,
        credential_values=scheduler_credential_values(
            project_assistant.id, "Other member personal scheduler"
        ),
    )

    listed = platform_user.client.schedulers.list(per_page=LIST_PAGE_SIZE)
    listed_ids = [item.id for item in listed.items]

    assert_that(
        listed_ids,
        has_item(own_scheduler.id),
        "The caller's own personal scheduler must stay in the default list.",
    )
    assert_that(
        listed_ids,
        not_(has_item(other_scheduler.id)),
        "Another member's personal scheduler must not appear in the default list.",
    )


def _scopes_by_id(client, owner_type) -> dict:
    """The scope of every row the client's list returns for the view, by scheduler id."""
    return {
        row.id: row.scope
        for row in SchedulerUtils(client).list_all_schedulers(owner_type)
    }


def _seeded_scopes(listed: dict, seeded: dict) -> dict:
    """The scope each seeded scheduler came back with, None for one the list left out."""
    return {name: listed.get(scheduler.id) for name, scheduler in seeded.items()}


@pytest.mark.scheduler
@pytest.mark.prod_regression
@pytest.mark.api
@pytest.mark.skipif(
    EnvironmentResolver.is_sandbox(),
    reason="Scheduler is disabled on sandbox environments",
)
@pytest.mark.parametrize(
    "owner_type, expected_scopes",
    PROJECT_ADMIN_LIST_VIEWS,
    ids=PROJECT_ADMIN_LIST_VIEW_IDS,
)
def test_list_scheduler_views_for_project_admin_state_the_scope_of_each_row(
    fresh_project_admin_client,
    project_admin_own_user_scheduler,
    project_a_scheduler,
    member_user_scheduler_in_project_a,
    project_b_scheduler,
    owner_type,
    expected_scopes,
):
    # @case unify-user-and-project-schedulers_TC_001
    seeded = {
        "own_user": project_admin_own_user_scheduler,
        "project_a": project_a_scheduler,
        "other_member_user": member_user_scheduler_in_project_a,
        "project_b": project_b_scheduler,
    }

    listed = _scopes_by_id(fresh_project_admin_client, owner_type)

    assert_that(
        _seeded_scopes(listed, seeded),
        equal_to({name: expected_scopes.get(name) for name in seeded}),
        f"ownerType={owner_type} must list exactly the project admin's own User scheduler "
        "and the Project scheduler of the administered project that the view covers, each "
        "stating its scope, never another member's User scheduler or a Project scheduler "
        "of a project the admin does not administer.",
    )
    assert_that(
        set(listed.values()) - set(expected_scopes.values()),
        equal_to(set()),
        f"ownerType={owner_type} listed a row of a scope the view does not cover.",
    )


@pytest.mark.scheduler
@pytest.mark.api
@pytest.mark.skipif(
    EnvironmentResolver.is_sandbox(),
    reason="Scheduler is disabled on sandbox environments",
)
@pytest.mark.parametrize(
    "caller_fixture",
    ["admin_client", "maintainer_client"],
    ids=["platform_admin", "maintainer"],
)
def test_list_scheduler_views_for_admin_and_maintainer_span_projects_but_not_user_rows(
    request, caller_fixture, project_a_scheduler, own_user_scheduler
):
    # @case unify-user-and-project-schedulers_TC_002
    caller = request.getfixturevalue(caller_fixture)

    project_view = _scopes_by_id(caller, "project")
    user_view = _scopes_by_id(caller, "user")

    assert_that(
        project_view.get(project_a_scheduler.id),
        equal_to(SCOPE_PROJECT),
        "The Project view must list a Project scheduler of a project the caller is not "
        "a member of.",
    )
    assert_that(
        set(project_view.values()),
        equal_to({SCOPE_PROJECT}),
        "The Project view must list Project schedulers only.",
    )
    assert_that(
        list(user_view),
        not_(has_item(own_user_scheduler.id)),
        "The User view must not list another user's User scheduler, even for an admin "
        "or maintainer.",
    )
    assert_that(
        set(user_view.values()) - {SCOPE_USER},
        equal_to(set()),
        "The User view must list User schedulers only.",
    )


@pytest.mark.scheduler
@pytest.mark.prod_regression
@pytest.mark.api
@pytest.mark.skipif(
    EnvironmentResolver.is_sandbox(),
    reason="Scheduler is disabled on sandbox environments",
)
@pytest.mark.parametrize(
    "owner_type, expected_scopes", MEMBER_LIST_VIEWS, ids=MEMBER_LIST_VIEW_IDS
)
def test_list_scheduler_views_for_member_without_project_admin_show_own_user_rows_only(
    platform_user,
    own_user_scheduler,
    other_member_user_scheduler,
    shared_project_scheduler,
    owner_type,
    expected_scopes,
):
    # @case unify-user-and-project-schedulers_TC_003
    seeded = {
        "own_user": own_user_scheduler,
        "other_member_user": other_member_user_scheduler,
        "shared_project": shared_project_scheduler,
    }

    listed = _scopes_by_id(platform_user.client, owner_type)

    assert_that(
        _seeded_scopes(listed, seeded),
        equal_to({name: expected_scopes.get(name) for name in seeded}),
        f"ownerType={owner_type} must list a member who administers no project only "
        "their own User scheduler, never another member's or a Project scheduler.",
    )
    assert_that(
        set(listed.values()) - set(expected_scopes.values()),
        equal_to(set()),
        f"ownerType={owner_type} listed a row of a scope the member may not see.",
    )


@pytest.mark.scheduler
@pytest.mark.api
@pytest.mark.skipif(
    EnvironmentResolver.is_sandbox(),
    reason="Scheduler is disabled on sandbox environments",
)
@pytest.mark.parametrize(
    "owner_type, expected_names",
    PROJECT_ADMIN_FILTER_OPTION_VIEWS,
    ids=PROJECT_ADMIN_FILTER_OPTION_VIEW_IDS,
)
def test_filter_options_cover_only_schedulers_visible_in_the_scope(
    fresh_project_admin_client,
    default_project_member,
    shared_project,
    project_admin_own_user_scheduler,
    project_a_scheduler,
    other_member_user_scheduler,
    project_b_scheduler,
    owner_type,
    expected_names,
):
    # @case unify-user-and-project-schedulers_TC_004
    seeded = {
        "own_user": project_admin_own_user_scheduler,
        "project_a": project_a_scheduler,
        "other_member_user": other_member_user_scheduler,
        "project_b": project_b_scheduler,
    }

    options = fresh_project_admin_client.schedulers.filter_options(
        owner_type=owner_type
    )

    offered_resource_ids = {resource.id for resource in options.resources}
    assert_that(
        {
            name
            for name, scheduler in seeded.items()
            if scheduler.resource_id in offered_resource_ids
        },
        equal_to(expected_names),
        f"ownerType={owner_type} must offer the resource of each scheduler visible in the "
        "scope, and never that of another user's User scheduler or of a project the "
        "admin does not administer.",
    )
    offered_project_names = {project.name for project in options.projects}
    assert_that(
        offered_project_names,
        has_item(default_project_member.project_a),
        f"ownerType={owner_type} must offer the administered project of the visible "
        "schedulers.",
    )
    assert_that(
        offered_project_names & {shared_project.name, default_project_member.project_b},
        equal_to(set()),
        f"ownerType={owner_type} must not offer the project of another user's User "
        "scheduler or of a project the admin does not administer.",
    )
