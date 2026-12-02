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

"""E2E check of the analytics of a charged request.

The project the analytics show for a request is the project whose budget was charged,
not the project the asset belongs to.

Covers:
    TC-41  A marketplace assistant of a project the user is not a member of: the analytics
           show the default project, or the personal project when there is no default
    A call the personal budget pays for in a member project X is shown under X, not under
    the personal project, and leaves X's budget figure equal to its key spend (CLI and web)
    A user removed from X still sees their own personally paid spend made in X
"""

import logging
from time import sleep

import pytest
from hamcrest import assert_that, close_to, equal_to, not_none

from codemie_test_harness.tests.test_data.budget_test_data import (
    BUDGET_CACHE_DELAY,
    CLI_BUDGET_CATEGORIES,
    CLI_CLIENT_HEADER,
    CLI_PROJECT_HEADER,
    DEFAULT_CLI_BUDGET_ID,
    PLATFORM_BUDGET_CATEGORIES,
    budget_chat_prompt,
    project_key_alias,
)
from codemie_test_harness.tests.utils.analytics_utils import AnalyticsUtils
from codemie_test_harness.tests.utils.proxy_utils import ProxyUtils

logger = logging.getLogger(__name__)


# ── TC-41 ──────────────────────────────────────────────────────────────────────


@pytest.mark.budget
@pytest.mark.analytics
@pytest.mark.api
@pytest.mark.enterprise
@pytest.mark.marketplace
@pytest.mark.timeout(1800)
@pytest.mark.parametrize(
    "has_default, expected_charged",
    [
        pytest.param(True, "default_project", id="with_default"),
        pytest.param(False, "personal", id="without_default"),
    ],
)
def test_analytics_shows_the_project_that_was_charged(
    has_default,
    expected_charged,
    keycloak_user_2,
    user2_id,
    user_utils,
    budget_project_factory,
    user1_published_assistant,
    user2_assistant_utils,
    analytics_utils,
):
    email, _ = keycloak_user_2
    assistant_project = budget_project_factory(PLATFORM_BUDGET_CATEGORIES, ())
    default_project = budget_project_factory(PLATFORM_BUDGET_CATEGORIES, (user2_id,))
    assistant = user1_published_assistant(assistant_project)
    if has_default:
        user_utils.set_default_project(user2_id, default_project)
    sleep(BUDGET_CACHE_DELAY)
    charged_projects = {"default_project": default_project, "personal": email}
    charged_project = charged_projects[expected_charged]

    logger.info(
        "Asking a marketplace assistant as a non-member: default set=%s, expecting %s",
        has_default,
        charged_project,
    )
    user2_assistant_utils.ask_assistant(assistant, budget_chat_prompt())

    assert_that(
        analytics_utils.wait_for_projects_with_spend(
            [assistant_project, default_project, email], charged_project, user2_id
        ),
        equal_to({charged_project}),
        "The analytics must show only the project whose budget was charged",
    )


# ── Personally paid call in a member project ──────────────────────────────────


def _cli_call(project, default_llm, proxy_utils, assistant_factory, assistant_utils):
    """CLI request naming ``project``; a member project without a CLI budget is paid
    by the personal CLI customer."""
    proxy_utils.send_messages_request(
        model=default_llm.base_name,
        messages=[{"role": "user", "content": budget_chat_prompt()}],
        extra_headers={**CLI_CLIENT_HEADER, CLI_PROJECT_HEADER: project},
    ).raise_for_status()


def _web_call(project, default_llm, proxy_utils, assistant_factory, assistant_utils):
    """Chat with an assistant of ``project``; a member project without a platform budget
    is paid by the personal customer."""
    assistant = assistant_factory(project_name=project)
    assistant_utils.ask_assistant(assistant, budget_chat_prompt())


@pytest.mark.budget
@pytest.mark.analytics
@pytest.mark.api
@pytest.mark.enterprise
@pytest.mark.timeout(1800)
@pytest.mark.parametrize(
    "send_call, project_categories, funded_category, personal_payer",
    [
        pytest.param(
            _cli_call, PLATFORM_BUDGET_CATEGORIES, "platform", "personal_cli", id="cli"
        ),
        pytest.param(_web_call, CLI_BUDGET_CATEGORIES, "cli", "personal", id="web"),
    ],
)
def test_personally_paid_call_in_member_project_is_shown_under_that_project(
    send_call,
    project_categories,
    funded_category,
    personal_payer,
    keycloak_user_2,
    user2_id,
    default_llm,
    user2_proxy_utils,
    user2_assistant,
    user2_assistant_utils,
    budget_project_factory,
    lite_llm_budget_utils,
    admin_project_utils,
    analytics_utils,
):
    # @case TC-001
    # Grounding: a personal fallback reports the named member project
    # (proxy_router.py:1222, settings.py:226); the projects filter matches attr_project
    # (spend_logs_repository.py:528); project figures count only rows a project customer
    # paid (spend_logs_repository.py:289).
    email, _ = keycloak_user_2
    member_project = budget_project_factory(project_categories, (user2_id,))
    sleep(BUDGET_CACHE_DELAY)
    keys = {
        "project_platform": project_key_alias(member_project, "platform"),
        "project_cli": project_key_alias(member_project, "cli"),
    }
    customers = {
        "personal": email,
        "personal_cli": f"{email}_{DEFAULT_CLI_BUDGET_ID}",
    }

    logger.info(
        "Personally paid call in member project %s (funded only for %s)",
        member_project,
        funded_category,
    )
    before = lite_llm_budget_utils.get_spends(keys, customers)
    send_call(
        member_project,
        default_llm,
        user2_proxy_utils,
        user2_assistant,
        user2_assistant_utils,
    )
    assert_that(
        lite_llm_budget_utils.wait_for_charged_sources(before, keys, customers),
        equal_to({personal_payer}),
        "Only the personal budget may pay for a call the member project has no budget for",
    )

    assert_that(
        analytics_utils.wait_for_projects_with_spend(
            [member_project, email], member_project, user2_id
        ),
        equal_to({member_project}),
        "The analytics must show the personally paid call under the member project it "
        "was made in, not under the personal project",
    )

    # The analytics read above shows the ledger holds the call, so this figure is current.
    # assumed: a null current_spending means the project has no spend in that category.
    funded_budget = admin_project_utils.get_project_category_budget(
        member_project, funded_category
    )
    assert_that(
        funded_budget,
        not_none(),
        f"The member project must list its {funded_category} budget",
    )
    assert_that(
        float(funded_budget.current_spending or 0.0),
        close_to(
            lite_llm_budget_utils.get_key_spend_by_alias(
                keys[f"project_{funded_category}"]
            ),
            0.0001,
        ),
        f"The project's {funded_category} current_spending must equal its key spend; "
        "a personally paid call must not add to it",
    )


@pytest.mark.budget
@pytest.mark.analytics
@pytest.mark.api
@pytest.mark.enterprise
@pytest.mark.timeout(1800)
def test_removed_member_still_sees_own_personally_paid_spend_in_project(
    regular_budget_user,
    default_llm,
    budget_project_factory,
    user1_project_utils,
    lite_llm_budget_utils,
):
    # @case TC-003
    # Grounding: the access predicate admits the caller's own rows paid by their own
    # customer in any project (spend_logs_repository.py:462, :466; query_builder.py:171).
    # A named project needs membership at call time (attribution_resolver.py:208), so the
    # user is removed after the call.
    email = regular_budget_user.email
    user_id = regular_budget_user.user_id
    member_project = budget_project_factory(PLATFORM_BUDGET_CATEGORIES, (user_id,))
    sleep(BUDGET_CACHE_DELAY)
    keys = {"project_cli": project_key_alias(member_project, "cli")}
    customers = {"personal_cli": f"{email}_{DEFAULT_CLI_BUDGET_ID}"}

    logger.info("Personally paid CLI call in member project %s", member_project)
    before = lite_llm_budget_utils.get_spends(keys, customers)
    ProxyUtils(regular_budget_user.client).send_messages_request(
        model=default_llm.base_name,
        messages=[{"role": "user", "content": budget_chat_prompt()}],
        extra_headers={**CLI_CLIENT_HEADER, CLI_PROJECT_HEADER: member_project},
    ).raise_for_status()
    assert_that(
        lite_llm_budget_utils.wait_for_charged_sources(before, keys, customers),
        equal_to({"personal_cli"}),
        "The personal CLI budget must pay for a call the member project has no CLI budget for",
    )

    logger.info("Removing the user from %s after the call", member_project)
    user1_project_utils.remove_user_from_project(member_project, user_id)
    sleep(BUDGET_CACHE_DELAY)

    assert_that(
        AnalyticsUtils(regular_budget_user.client).wait_for_projects_with_spend(
            [member_project], member_project, user_id
        ),
        equal_to({member_project}),
        "A user who is no longer a member must still see their own personally paid "
        "spend made in that project",
    )
