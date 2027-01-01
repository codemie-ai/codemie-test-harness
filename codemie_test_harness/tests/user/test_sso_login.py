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

"""API tests for what a sign-in through the identity provider writes into the platform.

The first sign-in creates the user, its memberships from the project claims of the token and its
personal project; a later one only takes profile changes over. Skipped on a stand with local
authentication, which has no identity provider.
"""

from typing import NamedTuple

import pytest
from codemie_sdk import CodeMieClient
from hamcrest import assert_that, equal_to, has_item, has_items, not_
from requests import HTTPError

from codemie_test_harness.tests.utils.base_utils import (
    assert_error_details,
    get_random_name,
)
from codemie_test_harness.tests.utils.client_factory import sign_in_or_fail
from codemie_test_harness.tests.utils.env_resolver import EnvironmentResolver
from codemie_test_harness.tests.utils.logger_util import setup_logger
from codemie_test_harness.tests.utils.user_lifecycle_utils import (
    LoggedInUser,
    delete_user_records,
    user_email,
)

logger = setup_logger(__name__)

identity_provider_only = pytest.mark.skipif(
    EnvironmentResolver.uses_local_auth(),
    reason="The deployment signs users in itself, without an identity provider",
)


class ClaimedProjects(NamedTuple):
    """Projects of the harness account and one project-shared data source in two of them."""

    administered: str
    joined: str
    joined_datasource_id: str
    foreign_datasource_id: str


@pytest.fixture
def new_sso_user(keycloak_utils, user_utils):
    """Factory: create an identity with project claims and get its client; nothing of it is in
    the platform until the client's first request. Returns (e-mail, client).

    The identity and the user the first request created are deleted after the test.
    """
    emails = []

    def _create(
        projects: list[str], admin_projects: list[str]
    ) -> tuple[str, CodeMieClient]:
        email = user_email("sso")
        emails.append(email)
        password = keycloak_utils.create_user_with_project_claims(
            email, projects, admin_projects
        )
        return email, sign_in_or_fail(email, password, "The first sign-in")

    yield _create
    for email in emails:
        delete_user_records(
            keycloak_utils, email, user_utils, user_utils.find_user_id(email)
        )


@pytest.fixture
def claimed_projects(
    new_sso_user, project, datasource_utils, created_datasources, default_embedding_llm
):
    """Three fresh shared projects; the token of the user names the first two.

    new_sso_user is requested first, so the projects are deleted before the user is.
    """
    administered, joined, foreign = (project().name for _ in range(3))
    for project_name in (joined, foreign):
        created_datasources.append(
            datasource_utils.create_file_datasource(
                project_name=project_name,
                shared_with_project=True,
                embeddings_model=default_embedding_llm.base_name,
                files=[
                    (f"{get_random_name()}.txt", b"Shared project notes.", "text/plain")
                ],
            )
        )
    return ClaimedProjects(
        administered, joined, *(datasource.id for datasource in created_datasources)
    )


@pytest.fixture
def shared_project_member(platform_user, project, project_utils):
    """(platform_user, project name): the signed-in user is a plain member of a shared project."""
    project_name = project().name
    project_utils.assign_user_to_project(
        project_name, platform_user.user_id, is_project_admin=False
    )
    # No pod has cached the user under the new token.
    platform_user.client.refresh_token()
    return platform_user, project_name


@pytest.fixture
def changed_email(platform_user, keycloak_utils):
    """The e-mail the test gives platform_user in the identity provider.

    platform_user deletes its identity by the original e-mail, so it is deleted by this one here.
    """
    email = user_email("renamed")
    yield email
    try:
        keycloak_utils.delete_user(email)
    except Exception as e:
        logger.warning(f"Failed to delete user {email}: {e}")


def _sign_in_again(user: LoggedInUser, what: str):
    """The profile the user reads after a new sign-in with its unchanged login name."""
    return sign_in_or_fail(user.email, user.password, what).users.about_me()


# @case translator-of-users-projects-memberships_TC_004
@identity_provider_only
@pytest.mark.user
@pytest.mark.prod_regression
@pytest.mark.requires_capability("retrieval")
@pytest.mark.api
def test_first_sso_login_grants_claimed_projects_and_personal_project(
    new_sso_user, claimed_projects
):
    """The first request of a new user returns its e-mail, the claimed projects (project admin
    only where the token says so) and the personal project. The user reads the project-shared
    data source of a claimed project and not the one of another project."""
    email, user_client = new_sso_user(
        projects=[claimed_projects.administered, claimed_projects.joined],
        admin_projects=[claimed_projects.administered],
    )

    profile = user_client.users.about_me()

    assert_that(profile.email, equal_to(email), "The profile must hold the e-mail")
    assert_that(
        {project.name: project.is_project_admin for project in profile.projects},
        equal_to(
            {
                claimed_projects.administered: True,
                claimed_projects.joined: False,
                email: False,
            }
        ),
        "The user must have the two claimed projects and the personal one, as project admin "
        "of the administered project only",
    )

    listed_ids = [ds.id for ds in user_client.datasources.list(per_page=200)]
    assert_that(
        listed_ids,
        has_item(claimed_projects.joined_datasource_id),
        "The project-shared data source of the claimed project must be listed",
    )
    assert_that(
        listed_ids,
        not_(has_item(claimed_projects.foreign_datasource_id)),
        "The data source of another project must not be listed",
    )
    assert_that(
        user_client.datasources.get(claimed_projects.joined_datasource_id).project_name,
        equal_to(claimed_projects.joined),
        "The user must read the data source of the claimed project",
    )
    with pytest.raises(HTTPError) as refused:
        user_client.datasources.get(claimed_projects.foreign_datasource_id)
    assert_error_details(
        refused.value.response,
        403,
        "You do not have the necessary permissions to read this entity.",
    )


# @case translator-of-users-projects-memberships_TC_005
@identity_provider_only
@pytest.mark.user
@pytest.mark.prod_regression
@pytest.mark.api
def test_repeat_sso_login_after_email_change_replaces_only_the_personal_project(
    shared_project_member, changed_email, keycloak_utils
):
    """A repeat sign-in changes nothing. After an e-mail change in the identity provider the
    next one keeps the user and its shared project, and the personal project named like the new
    e-mail replaces the old one."""
    user, shared_project = shared_project_member
    first = user.client.users.about_me()
    assert_that(
        [project.name for project in first.projects],
        has_items(shared_project, user.email),
        "Precondition: the user has the shared and the personal project",
    )

    repeated = _sign_in_again(user, "The repeat sign-in without a change")

    assert_that(
        (repeated.user_id, repeated.email, {p.name for p in repeated.projects}),
        equal_to((first.user_id, first.email, {p.name for p in first.projects})),
        "A repeat sign-in must keep the user id, the e-mail and the projects",
    )

    keycloak_utils.set_email(user.email, changed_email)
    renamed = _sign_in_again(
        user,
        "The sign-in with the unchanged login name after the e-mail change "
        "(the identity provider may tie the login name to the e-mail)",
    )

    assert_that(
        (renamed.user_id, renamed.email),
        equal_to((first.user_id, changed_email)),
        "The same user must have the new e-mail",
    )
    project_names = [project.name for project in renamed.projects]
    assert_that(
        project_names,
        has_items(shared_project, changed_email),
        "The user must keep the shared project and have a personal one for the new e-mail",
    )
    assert_that(
        project_names,
        not_(has_item(user.email)),
        "The personal project of the old e-mail must be gone",
    )
