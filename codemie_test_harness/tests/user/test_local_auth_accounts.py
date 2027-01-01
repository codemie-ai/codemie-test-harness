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

"""API tests for accounts of a local-auth deployment: sign-up, own e-mail change, admin creation.

These routes answer only where the platform itself keeps the passwords, so every test is
skipped on a stand that signs users in through an identity provider.
"""

import time

import pytest
from hamcrest import (
    assert_that,
    equal_to,
    has_item,
    has_length,
    has_properties,
    not_none,
)

from codemie_test_harness.tests.test_data.local_account_test_data import (
    EMAIL_CHANGES,
    new_local_account,
)
from codemie_test_harness.tests.utils.cli_analytics_api_utils import (
    stored_platform_roles,
)
from codemie_test_harness.tests.utils.client_factory import sign_in_or_fail
from codemie_test_harness.tests.utils.env_resolver import EnvironmentResolver
from codemie_test_harness.tests.utils.local_user_utils import LocalUserUtils
from codemie_test_harness.tests.utils.logger_util import setup_logger
from codemie_test_harness.tests.utils.user_utils import wait_until_auth_cache_expired

logger = setup_logger(__name__)

local_auth_only = pytest.mark.skipif(
    not EnvironmentResolver.uses_local_auth(),
    reason="Local accounts exist only on a deployment with local authentication",
)


@pytest.fixture
def local_account(client):
    """Data of an account the test creates; the account is deleted after the test."""
    account = new_local_account()
    yield account
    try:
        LocalUserUtils(client).delete_user(account.email)
    except Exception as e:
        logger.warning(f"Failed to delete user {account.email}: {e}")


@pytest.fixture
def user_changing_email(client, platform_user):
    """A platform_user whose e-mail the test changes.

    platform_user finds its user by the original e-mail, so this one is deleted by id.
    """
    yield platform_user
    try:
        LocalUserUtils(client).delete_user_by_id(platform_user.user_id)
    except Exception as e:
        logger.warning(f"Failed to delete user {platform_user.user_id}: {e}")


# The sign-up route accepts 3 calls per hour: one call per run, so no reruns for this test.
# @case translator-of-users-projects-memberships_TC_001
@local_auth_only
@pytest.mark.flaky(reruns=0)
@pytest.mark.oss_standalone
@pytest.mark.user
@pytest.mark.api
def test_sign_up_creates_account_that_logs_in_with_a_personal_project(
    client, user_utils, local_account
):
    """A sign-up without e-mail verification returns a token and the new user and creates the
    personal project; the user then logs in with e-mail and password and has one project named
    like the e-mail."""
    registration = client.users.register_local_account(
        email=local_account.email,
        username=local_account.username,
        password=local_account.password,
    )

    assert_that(
        registration.access_token,
        not_none(),
        "The sign-up returned no access token. When the answer is only a message, e-mail "
        "verification is on at this stand (EMAIL_VERIFICATION_ENABLED) and this test needs it "
        f"off. Message: {registration.message}",
    )
    assert_that(
        registration.user.email,
        equal_to(local_account.email),
        "The sign-up must return the user with the e-mail that was sent",
    )
    # Read as the admin before the login: the login would create a missing personal project.
    assert_that(
        user_utils.get_user_project_names(registration.user.id),
        has_item(local_account.email),
        "The sign-up itself must create the personal project",
    )

    user_client = sign_in_or_fail(
        local_account.email, local_account.password, "The login of the new account"
    )
    profile = user_client.users.about_me()

    assert_that(
        profile.email,
        equal_to(local_account.email),
        "The profile must hold the e-mail of the sign-up",
    )
    personal = [p for p in profile.projects if p.name == local_account.email]
    assert_that(
        personal, has_length(1), "The user must have one project named like the e-mail"
    )
    assert_that(
        personal[0].is_project_admin,
        equal_to(False),
        "The user must not be project admin of the personal project",
    )


# @case translator-of-users-projects-memberships_TC_002
@local_auth_only
@pytest.mark.oss_standalone
@pytest.mark.user
@pytest.mark.parametrize("change", EMAIL_CHANGES, ids=lambda change: change.label)
@pytest.mark.api
def test_own_email_change_keeps_one_matching_personal_project(
    user_changing_email, change
):
    """A new address replaces the personal project with one named like it; the same address in
    another letter case keeps the original project."""
    users = user_changing_email.client.users
    old_email = user_changing_email.email
    new_email = change.new_email(old_email)
    assert_that(
        [project.name for project in users.about_me().projects],
        has_item(old_email),
        "Precondition: the user has the personal project of the original e-mail",
    )

    updated = users.update_profile(email=new_email)
    changed_at = time.monotonic()

    assert_that(
        updated.email, equal_to(new_email), "The answer must hold the new e-mail"
    )
    wait_until_auth_cache_expired(changed_at)
    profile = users.about_me()
    assert_that(
        profile.email, equal_to(new_email), "The profile must hold the new e-mail"
    )
    either_email = {old_email.lower(), new_email.lower()}
    assert_that(
        [p.name for p in profile.projects if p.name.lower() in either_email],
        equal_to([change.personal_project(old_email, new_email)]),
        "The user must have exactly one personal project, the expected one",
    )


# @case translator-of-users-projects-memberships_TC_003
@local_auth_only
@pytest.mark.oss_standalone
@pytest.mark.user
@pytest.mark.parametrize(
    "is_admin",
    [pytest.param(False, id="plain_user"), pytest.param(True, id="platform_admin")],
)
@pytest.mark.api
def test_user_created_by_admin_has_requested_role_and_personal_project(
    client, user_utils, local_account, is_admin
):
    """The stored flags of a user an admin creates are the requested ones; the user logs in with
    that role and has a personal project."""
    created = client.admin.create_local_user(
        email=local_account.email,
        username=local_account.username,
        password=local_account.password,
        is_admin=is_admin,
    )

    assert_that(
        created,
        has_properties(is_admin=is_admin, is_auditor=False, is_active=True),
        "The create answer must hold an active user with the requested role and no auditor role",
    )
    assert_that(
        user_utils.get_admin_user(created.id),
        has_properties(
            email=local_account.email,
            is_admin=is_admin,
            is_maintainer=False,
            is_active=True,
        ),
        "The stored user must be active, with the requested admin flag and no maintainer role",
    )
    assert_that(
        stored_platform_roles(client, created.id),
        equal_to({"is_admin": is_admin, "is_maintainer": False, "is_auditor": False}),
        "The stored user must have the requested role only",
    )
    user_client = sign_in_or_fail(
        local_account.email, local_account.password, "The login of the created user"
    )
    profile = user_client.users.about_me()
    assert_that(
        profile.is_admin,
        equal_to(is_admin),
        "The signed-in user must have the requested role",
    )
    assert_that(
        [project.name for project in profile.projects],
        has_item(local_account.email),
        "The user must have the personal project named like the e-mail",
    )
