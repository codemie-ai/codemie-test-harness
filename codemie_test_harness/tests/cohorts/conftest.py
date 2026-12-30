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

"""Fixtures of the cohort API tests; the shared ones are in tests/conftest.py."""

import pytest

from codemie_test_harness.tests.utils.cohort_utils import (
    CohortFactory,
    pick_cli_only_model,
    pick_cohort_models,
    pick_router,
)
from codemie_test_harness.tests.utils.datasource_utils import DataSourceUtils
from codemie_test_harness.tests.utils.logger_util import setup_logger
from codemie_test_harness.tests.utils.user_model_override_utils import (
    platform_default_of,
)

logger = setup_logger(__name__)


@pytest.fixture(scope="module")
def shared_cohort(
    cohort_utils, cohort_user, second_cohort_user, third_cohort_user, cohort_models
):
    """A cohort of the three cohort users limited to A and B, default B.

    One per module: the tests read it or send it requests that must be refused.
    """
    factory = CohortFactory(cohort_utils)
    try:
        yield factory(
            [cohort_user.email, second_cohort_user.email, third_cohort_user.email],
            models=[cohort_models["A"], cohort_models["B"]],
            default_model=cohort_models["B"],
        )
    finally:
        factory.delete_all()


@pytest.fixture(scope="module")
def enriched_users(cohort_utils):
    """Up to 100 users who have a country in Enrichment, to take filter values from."""
    return cohort_utils.enriched_users()


@pytest.fixture(scope="module")
def predefined_cohorts(cohort_utils):
    """Every predefined cohort of the stand."""
    return cohort_utils.list_all(type="predefined")


@pytest.fixture(scope="module")
def cli_only_model(client):
    """Base name of a model web chat cannot start on."""
    return pick_cli_only_model(client)


@pytest.fixture(scope="module")
def cohort_router(cohort_user):
    """A router cohort_user sees, whose classifier is not one of its tiers."""
    return pick_router(cohort_user.client)


@pytest.fixture(scope="module")
def model_outside_router(client, cohort_user, cohort_router):
    """A regular chat model the router does not call."""
    candidates = pick_cohort_models(
        len(cohort_router.called) + 1, client, cohort_user.client
    )
    return next(name for name in candidates if name not in cohort_router.called)


@pytest.fixture
def cohort_models_and_default(client, cohort_models):
    """``cohort_models`` plus the platform default as "P"."""
    return {**cohort_models, "P": platform_default_of(client)}


@pytest.fixture
def member_datasource_utils(cohort_user):
    """Datasource calls as cohort_user."""
    return DataSourceUtils(cohort_user.client)


@pytest.fixture
def member_datasources(member_datasource_utils, cohort_project):
    """List collecting the datasources a test makes in cohort_project; deleted before the project."""
    datasources = []
    yield datasources
    for datasource in reversed(datasources):
        member_datasource_utils.safe_delete_datasource(datasource)


@pytest.fixture
def publish_assistant_as_global(marketplace_management_utils, assistant_utils):
    """Factory ``(assistant_id, categories)``: publishes as the harness admin, whose publish is
    approved at once, and unpublishes after the test."""
    published = []

    def _publish(assistant_id, categories):
        response = marketplace_management_utils.publish(assistant_id, categories)
        published.append(assistant_id)
        return response

    yield _publish
    for assistant_id in published:
        try:
            assistant_utils.unpublish_assistant_from_marketplace(assistant_id)
        except Exception as e:
            logger.warning(f"Failed to unpublish assistant {assistant_id}: {e}")
