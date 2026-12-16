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

"""API tests for the project filter of the assistant list (GET /v1/assistants)."""

from typing import NamedTuple

import pytest
from codemie_sdk import CodeMieClient
from hamcrest import assert_that, equal_to, has_item, has_items, not_

from codemie_test_harness.tests.test_data.assistant_project_filter_test_data import (
    MARKETPLACE_SCOPE,
)
from codemie_test_harness.tests.utils.assistant_utils import AssistantUtils
from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.client_factory import get_client
from codemie_test_harness.tests.utils.logger_util import setup_logger
from codemie_test_harness.tests.utils.project_utils import ProjectUtils

logger = setup_logger(__name__)


class OutsideProjectAssistant(NamedTuple):
    """A non-global assistant in a third project of isolated_user, and a client that sees it."""

    assistant: object
    client: CodeMieClient


@pytest.fixture
def outside_project_assistant(isolated_user, project_utils, default_llm):
    """An assistant in a third project of isolated_user, outside project_a and project_b.

    The client is logged in after the project exists, because a token carries the
    memberships it had at login. The assistant and the project are deleted after the test.
    """
    project_name = get_random_name()
    ProjectUtils(isolated_user.client).create_project(name=project_name)
    assistant = None
    try:
        client = get_client(
            username=isolated_user.email, password=isolated_user.password
        )
        assistant = AssistantUtils(client).create_assistant(
            llm_model_type=default_llm.base_name, project_name=project_name
        )
        yield OutsideProjectAssistant(assistant, client)
    finally:
        if assistant is not None:
            try:
                AssistantUtils(client).delete_assistant(assistant)
            except Exception as e:
                logger.warning(f"Failed to delete assistant {assistant.id}: {e}")
        project_utils.delete_project_cascade_quietly(project_name)


@pytest.mark.assistant
@pytest.mark.api
def test_marketplace_list_filtered_by_several_projects_returns_each_projects_assistants(
    isolated_user, isolated_assistant, outside_project_assistant
):
    # @case personal-project-filter-email-casing_TC_006
    in_project_a = isolated_assistant()
    in_project_b = isolated_assistant(project_name=isolated_user.project_b)
    outside = outside_project_assistant.assistant
    list_client = outside_project_assistant.client

    unfiltered = list_client.assistants.list(
        minimal_response=False, scope=MARKETPLACE_SCOPE, per_page=200
    )
    assert_that(
        [a.id for a in unfiltered],
        has_items(in_project_a.id, in_project_b.id, outside.id),
        "without a project filter the list should hold the assistant of the third project too",
    )

    listed = list_client.assistants.list(
        minimal_response=False,
        scope=MARKETPLACE_SCOPE,
        filters={"project": [isolated_user.project_a, isolated_user.project_b]},
        per_page=200,
    )

    listed_ids = [a.id for a in listed]
    assert_that(
        listed_ids,
        has_items(in_project_a.id, in_project_b.id),
        "the list filtered by two projects should hold the assistants of both",
    )
    assert_that(
        listed_ids,
        not_(has_item(outside.id)),
        "the list filtered by two projects should not hold the assistant of a third project",
    )
    by_id = {a.id: a for a in listed}
    assert_that(
        {
            a.id: (a.project, a.is_global)
            for a in (by_id[in_project_a.id], by_id[in_project_b.id])
        },
        equal_to(
            {
                in_project_a.id: (isolated_user.project_a, False),
                in_project_b.id: (isolated_user.project_b, False),
            }
        ),
        "each listed assistant should be a non-global assistant of its own project",
    )
