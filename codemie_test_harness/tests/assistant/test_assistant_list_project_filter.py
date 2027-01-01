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

"""API tests for the assistants a caller gets by project: the project filter of the list
(GET /v1/assistants) and the project limit of an external user on global assistants."""

from typing import NamedTuple

import pytest
from hamcrest import assert_that, equal_to, has_item, has_items, not_
from requests import HTTPError

from codemie_test_harness.tests.test_data.assistant_project_filter_test_data import (
    MARKETPLACE_SCOPE,
)
from codemie_test_harness.tests.test_data.marketplace_approval_gate_test_data import (
    publish_ready_content,
)
from codemie_test_harness.tests.utils.assistant_utils import AssistantUtils
from codemie_test_harness.tests.utils.base_utils import assert_error_details
from codemie_test_harness.tests.utils.client_factory import get_client
from codemie_test_harness.tests.utils.logger_util import setup_logger
from codemie_test_harness.tests.utils.user_lifecycle_utils import (
    LoggedInUser,
    delete_user_records,
    new_user,
    user_email,
)

logger = setup_logger(__name__)


class MemberAssistants(NamedTuple):
    """The ids of a plain member's own assistants, one in each of three projects."""

    in_project_a: str
    in_project_b: str
    in_personal_project: str


@pytest.fixture
def member_assistants(default_project_member, default_llm):
    """One non-global assistant of default_project_member in each project it belongs to.

    The member's token is refreshed first: it logged in before it joined project_a and
    project_b, and a backend pod may have cached its profile by the old token. The
    assistants are deleted after the test, also when creating one of them fails.
    """
    default_project_member.client.refresh_token()
    assistant_utils = AssistantUtils(default_project_member.client)
    created = []
    try:
        for project_name in (
            default_project_member.project_a,
            default_project_member.project_b,
            default_project_member.personal_project,
        ):
            created.append(
                assistant_utils.create_assistant(
                    llm_model_type=default_llm.base_name, project_name=project_name
                )
            )
        yield MemberAssistants(*(assistant.id for assistant in created))
    finally:
        for assistant in created:
            try:
                assistant_utils.delete_assistant(assistant)
            except Exception as e:
                logger.warning(f"Failed to delete assistant {assistant.id}: {e}")


@pytest.mark.assistant
@pytest.mark.api
def test_marketplace_list_filtered_by_several_projects_returns_each_projects_assistants(
    default_project_member, member_assistants
):
    # @case personal-project-filter-email-casing_TC_006
    # Listed by a plain member: an admin's list is not limited to the assistants the caller
    # may access, so it does not show whether that rule handles several projects.
    list_client = default_project_member.client

    unfiltered = list_client.assistants.list(
        minimal_response=False, scope=MARKETPLACE_SCOPE, per_page=200
    )
    assert_that(
        [a.id for a in unfiltered],
        has_items(*member_assistants),
        "without a project filter the list should hold the assistant of the third project too",
    )

    listed = list_client.assistants.list(
        minimal_response=False,
        scope=MARKETPLACE_SCOPE,
        filters={
            "project": [
                default_project_member.project_a,
                default_project_member.project_b,
            ]
        },
        per_page=200,
    )

    by_id = {a.id: (a.project, a.is_global) for a in listed}
    assert_that(
        {
            assistant_id: by_id.get(assistant_id)
            for assistant_id in (
                member_assistants.in_project_a,
                member_assistants.in_project_b,
            )
        },
        equal_to(
            {
                member_assistants.in_project_a: (
                    default_project_member.project_a,
                    False,
                ),
                member_assistants.in_project_b: (
                    default_project_member.project_b,
                    False,
                ),
            }
        ),
        "the list filtered by two projects should hold the non-global assistant of each",
    )
    assert_that(
        list(by_id),
        not_(has_item(member_assistants.in_personal_project)),
        "the list filtered by two projects should not hold the assistant of a third project",
    )


@pytest.fixture
def external_user(keycloak_utils, user_utils):
    """A fresh external user, signed in once; deleted after the test."""
    email = user_email("external")
    with new_user(keycloak_utils, email, admin=False, external=True) as password:
        user_client = get_client(username=email, password=password)
        user_id = user_client.users.about_me().user_id
        try:
            yield LoggedInUser(email, password, user_id, user_client)
        finally:
            delete_user_records(
                keycloak_utils, email, user_utils, user_id, identity=False
            )


@pytest.fixture
def global_assistants(
    external_user,
    project,
    project_utils,
    assistant_factory,
    assistant_utils,
    default_llm,
    marketplace_core_gates,
):
    """Two assistants the harness admin published to the marketplace: one of a project
    external_user is a member of, one of a project it is not. Returned in this order."""
    own_project, other_project = project().name, project().name
    project_utils.assign_user_to_project(
        own_project, external_user.user_id, is_project_admin=False
    )
    # No pod has cached the user under the new token.
    external_user.client.refresh_token()
    published = []
    for project_name in (own_project, other_project):
        assistant = assistant_factory.create(
            llm_model_type=default_llm.base_name,
            project_name=project_name,
            **publish_ready_content(marketplace_core_gates),
        )
        assistant_utils.publish_assistant_to_marketplace(
            assistant.id, categories=["quality-assurance"], ignore_recommendations=True
        )
        published.append(assistant)
    return published


def _marketplace_ids(list_client, name: str) -> list[str]:
    """Ids of the marketplace assistants the caller finds by name."""
    listed = list_client.assistants.list(
        scope="marketplace", filters={"search": name}, per_page=200
    )
    return [assistant.id for assistant in listed]


# @case translator-of-users-projects-memberships_TC_014
@pytest.mark.assistant
@pytest.mark.api
def test_external_user_gets_global_assistant_of_own_project_only(
    external_user, platform_user, global_assistants
):
    """An external user opens and finds a global assistant of a project it belongs to, and
    neither opens nor finds one of another project; an internal user opens both."""
    own, other = global_assistants
    external, internal = external_user.client, platform_user.client

    assert_that(
        external.assistants.get(own.id).id,
        equal_to(own.id),
        "The external user must open the global assistant of its project",
    )
    with pytest.raises(HTTPError) as refused:
        external.assistants.get(other.id)
    assert_error_details(
        refused.value.response,
        401,
        "You do not have the necessary permissions to view this entity.",
    )

    assert_that(
        _marketplace_ids(external, own.name),
        has_item(own.id),
        "The external user must find the global assistant of its project",
    )
    assert_that(
        _marketplace_ids(external, other.name),
        not_(has_item(other.id)),
        "The external user must not find the global assistant of another project",
    )

    assert_that(
        [internal.assistants.get(assistant.id).id for assistant in (own, other)],
        equal_to([own.id, other.id]),
        "An internal user must open both global assistants",
    )
