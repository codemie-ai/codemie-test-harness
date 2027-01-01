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

import time

import pytest
from hamcrest import assert_that, equal_to, is_not, empty

from codemie_test_harness.tests.utils.cli_analytics_api_utils import (
    stored_platform_roles,
)
from codemie_test_harness.tests.utils.user_utils import (
    UserUtils,
    wait_until_auth_cache_expired,
)


@pytest.mark.user
@pytest.mark.api
@pytest.mark.oss_standalone
def test_default_user_cannot_get_admin_user_by_id(user_utils, default_user_utils):
    me = user_utils.get_about_me()
    status = default_user_utils.get_admin_user_status_code(me.user_id)

    assert_that(
        status,
        equal_to(403),
        "Default user should be denied access to admin user detail endpoint",
    )


@pytest.mark.user
@pytest.mark.api
@pytest.mark.oss_standalone
def test_default_user_cannot_update_user(default_user_utils, platform_user):
    status = default_user_utils.update_admin_user_status_code(
        platform_user.user_id, name="hacker"
    )

    assert_that(
        status,
        equal_to(403),
        "Default user should be denied access to update user endpoint",
    )


@pytest.mark.user
@pytest.mark.api
@pytest.mark.oss_standalone
def test_default_user_cannot_deactivate_user(default_user_utils, platform_user):
    status = default_user_utils.deactivate_user_status_code(platform_user.user_id)

    assert_that(
        status,
        equal_to(403),
        "Default user should be denied access to deactivate user endpoint",
    )


@pytest.mark.user
@pytest.mark.api
@pytest.mark.oss_standalone
def test_default_user_cannot_reactivate_user(
    user_utils, default_user_utils, deactivated_user
):
    # @case platform-admins-deactivate-reactivate-users_TC_004
    _, user_id, _ = deactivated_user

    status = default_user_utils.reactivate_user_status_code(user_id)

    assert_that(
        status,
        equal_to(403),
        "Default user should be denied access to reactivate user endpoint",
    )
    assert_that(
        user_utils.get_admin_user(user_id).is_active,
        equal_to(False),
        "The user must stay deactivated after the refused reactivation",
    )


@pytest.mark.user
@pytest.mark.api
@pytest.mark.oss_standalone
def test_admin_user_can_list_users(user_utils):
    response = user_utils.list_admin_users()

    assert_that(
        response.data,
        is_not(empty()),
        "Admin user should receive a non-empty user list",
    )


@pytest.mark.user
@pytest.mark.api
@pytest.mark.oss_standalone
def test_admin_user_can_get_user_by_id(user_utils):
    me = user_utils.get_about_me()
    status = user_utils.get_admin_user_status_code(me.user_id)

    assert_that(
        status,
        equal_to(200),
        "Admin user should be able to access admin user detail endpoint",
    )


@pytest.mark.user
@pytest.mark.api
@pytest.mark.oss_standalone
def test_admin_cannot_promote_user_to_admin(admin_user_utils, platform_user):
    user_id = platform_user.user_id
    status = admin_user_utils.update_admin_user_status_code(user_id, is_admin=True)

    assert_that(
        status,
        equal_to(403),
        "Admin-only user should be denied when attempting to set is_admin flag (Maintainer-only operation)",
    )


@pytest.mark.user
@pytest.mark.api
@pytest.mark.oss_standalone
def test_admin_cannot_set_maintainer_flag(admin_user_utils, platform_user):
    user_id = platform_user.user_id
    status = admin_user_utils.update_admin_user_status_code(user_id, is_maintainer=True)

    assert_that(
        status,
        equal_to(403),
        "Admin-only user should be denied when attempting to set is_maintainer flag (Maintainer-only operation)",
    )


@pytest.mark.user
@pytest.mark.api
@pytest.mark.oss_standalone
def test_maintainer_can_promote_user_to_admin(user_utils, platform_user):
    user_id = platform_user.user_id
    user_utils.update_admin_user(user_id, is_admin=True)

    detail = user_utils.get_admin_user(user_id)
    assert_that(
        detail.is_admin,
        equal_to(True),
        "Maintainer should be able to promote a user to admin",
    )


@pytest.mark.user
@pytest.mark.api
@pytest.mark.oss_standalone
def test_maintainer_can_set_maintainer_flag(user_utils, platform_user):
    user_id = platform_user.user_id
    user_utils.update_admin_user(user_id, is_maintainer=True)

    detail = user_utils.get_admin_user(user_id)
    assert_that(
        detail.is_maintainer,
        equal_to(True),
        "Maintainer should be able to set is_maintainer flag on another user",
    )


# @case translator-of-users-projects-memberships_TC_011
@pytest.mark.user
@pytest.mark.oss_standalone
@pytest.mark.parametrize("role", ["is_admin", "is_auditor"])
@pytest.mark.api
def test_platform_role_is_effective_only_between_grant_and_revoke(
    client, user_utils, platform_user, second_platform_user, role
):
    """Reading another user's memberships needs a platform role: the user is refused before the
    grant, allowed after it and refused again after the revoke."""
    acting_utils = UserUtils(platform_user.client)
    other_user_id = second_platform_user.user_id
    assert_that(
        acting_utils.get_user_projects_status_code(other_user_id),
        equal_to(403),
        "A user without a platform role must be refused",
    )

    user_utils.update_admin_user(platform_user.user_id, **{role: True})
    wait_until_auth_cache_expired(time.monotonic())
    assert_that(
        acting_utils.get_user_projects_status_code(other_user_id),
        equal_to(200),
        f"The user must be allowed after {role} is granted",
    )

    user_utils.update_admin_user(platform_user.user_id, **{role: False})
    wait_until_auth_cache_expired(time.monotonic())
    assert_that(
        acting_utils.get_user_projects_status_code(other_user_id),
        equal_to(403),
        f"The user must be refused after {role} is revoked",
    )
    assert_that(
        stored_platform_roles(client, platform_user.user_id)[role],
        equal_to(False),
        f"The user detail must show {role} as false after the revoke",
    )
