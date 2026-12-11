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

import pytest
from hamcrest import assert_that, equal_to, has_items

from codemie_test_harness.tests.test_data.assistant_project_filter_test_data import (
    MARKETPLACE_SCOPE,
)


@pytest.mark.assistant
@pytest.mark.api
def test_marketplace_list_filtered_by_several_projects_returns_each_projects_assistants(
    isolated_user, isolated_assistant
):
    # @case personal-project-filter-email-casing_TC_006
    in_project_a = isolated_assistant()
    in_project_b = isolated_assistant(project_name=isolated_user.project_b)

    listed = isolated_user.client.assistants.list(
        minimal_response=False,
        scope=MARKETPLACE_SCOPE,
        filters={"project": [isolated_user.project_a, isolated_user.project_b]},
        per_page=200,
    )

    assert_that(
        [a.id for a in listed],
        has_items(in_project_a.id, in_project_b.id),
        "the list filtered by two projects should hold the assistants of both",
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
