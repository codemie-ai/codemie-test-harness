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

"""UI tests for Customer Configuration administration page.

Covers:
  SC-04 — Admin edits and resets config from Administration page (AC-24, 25, 27, 29)
  Settings sidebar — which roles see the 'Customer Configuration' tab; the 'Access Control' tab
  is hidden while its feature flag is off

Pattern:
  API used for cleanup only; all assertions are via the browser / page object.
"""

from __future__ import annotations

import pytest

from codemie_test_harness.tests.ui.pageobject.administration.customer_configuration_page import (
    CustomerConfigurationPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.project_management_page import (
    ProjectManagementPage,
)
from codemie_test_harness.tests.ui.pageobject.administration.settings_sidebar_page import (
    SettingsSidebarPage,
)
from codemie_test_harness.tests.ui.test_data.administration_test_data import (
    COMPONENT_ID_CHAT_DISCLAIMER,
    SIDEBAR_ITEM_ACCESS_CONTROL,
    SIDEBAR_ITEM_CUSTOMER_CONFIGURATION,
    get_disclaimer_form_data,
)
from codemie_test_harness.tests.ui.test_data.auditor_test_data import (
    SIDEBAR_ITEM_PROJECTS,
)

# ── Constants ─────────────────────────────────────────────────────────────────

_COMPONENT_ID = COMPONENT_ID_CHAT_DISCLAIMER

# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture(scope="function")
def customer_config_page(page):
    """Navigate to the Customer Configuration page and return the page object."""
    pom = CustomerConfigurationPage(page)
    pom.navigate_to()
    return pom


@pytest.fixture(scope="function")
def ensure_config_reset(customer_config_utils):
    """Ensure the chatDisclaimer setting is reset to default in teardown."""
    yield
    try:
        customer_config_utils.reset_setting(_COMPONENT_ID)
    except Exception:
        pass


# ── SC-04: Admin edits and resets config via UI ───────────────────────────────


@pytest.mark.xdist_group(name="chat_disclaimer")
@pytest.mark.customer_configuration
@pytest.mark.ui
def test_admin_can_edit_and_reset_customer_configuration(
    page, customer_config_page, ensure_config_reset
):
    """SC-04: Admin navigates to Customer Configuration, edits the disclaimer,
    observes the Overridden marker, then resets and sees Default from config.

    Covers AC-24 (reset restores default), AC-25 (fields match declarations),
    AC-27 (current value visible), AC-29 (default-from-config marker visible).
    """
    form_data = get_disclaimer_form_data()

    # ── AC-29: Page renders correctly with Default from config marker ────────
    customer_config_page.should_see_page_heading()
    customer_config_page.should_see_chat_disclaimer_card()
    customer_config_page.should_see_default_marker()

    # ── AC-25 / AC-27: Form controls are visible (match declarations schema) ─
    customer_config_page.should_see_disclaimer_switch()
    customer_config_page.should_see_disclaimer_text_field()

    # ── Edit: enable switch and fill disclaimer text ─────────────────────────
    customer_config_page.enable_disclaimer_switch()
    customer_config_page.fill_disclaimer_text(form_data.disclaimer_text)
    customer_config_page.click_save()

    # ── AC-27: Override marker appears after saving ──────────────────────────
    customer_config_page.should_see_overridden_marker()
    customer_config_page.should_have_disclaimer_text(form_data.disclaimer_text)

    # ── AC-24: Reset restores the Default from config marker ─────────────────
    customer_config_page.click_reset_to_default()
    customer_config_page.should_see_default_marker()


# ── Settings sidebar: tab visibility by role ──────────────────────────────────


# @case access-control-ui-people-roles_TC_001
@pytest.mark.customer_configuration
@pytest.mark.parametrize(
    "acting_credentials",
    [
        pytest.param("admin_user", id="admin"),
        pytest.param("maintainer", id="maintainer"),
    ],
    indirect=True,
)
@pytest.mark.ui
def test_customer_configuration_tab_is_shown_and_opens_the_page_for_admin_and_maintainer(
    page,
):
    """Settings lists the 'Customer Configuration' tab for a platform admin and for a
    maintainer, and the tab opens the Customer Configuration page."""
    sidebar = SettingsSidebarPage(page).open_with_config_and_permissions_loaded()
    sidebar.should_have_sidebar_items([SIDEBAR_ITEM_CUSTOMER_CONFIGURATION])

    sidebar.open_sidebar_item(SIDEBAR_ITEM_CUSTOMER_CONFIGURATION)

    CustomerConfigurationPage(page).should_see_page_heading()


# @case access-control-ui-people-roles_TC_002
@pytest.mark.customer_configuration
@pytest.mark.parametrize(
    "acting_credentials",
    [
        pytest.param("platform_user", id="plain user"),
        pytest.param("project_admin_member", id="project admin"),
        pytest.param("cli_auditor", id="auditor"),
    ],
    indirect=True,
)
@pytest.mark.ui
def test_customer_configuration_tab_is_hidden_without_admin_or_maintainer_role(page):
    """A user without the Admin or Maintainer role (a plain user, a project admin, an auditor)
    sees 'Projects management' in Settings but no 'Customer Configuration' tab, once the
    config, the permissions and the current user are loaded."""
    sidebar = SettingsSidebarPage(page).open_with_config_and_permissions_loaded()
    sidebar.open_sidebar_item(SIDEBAR_ITEM_PROJECTS)
    ProjectManagementPage(page).should_be_open()

    sidebar.should_have_sidebar_items([SIDEBAR_ITEM_PROJECTS])
    sidebar.should_not_have_sidebar_items([SIDEBAR_ITEM_CUSTOMER_CONFIGURATION])


# @case access-control-ui-people-roles_TC_003
@pytest.mark.customer_configuration
@pytest.mark.parametrize(
    "acting_credentials",
    [
        pytest.param("admin_user", id="admin"),
        pytest.param("maintainer", id="maintainer"),
        pytest.param("project_admin_member", id="project admin"),
    ],
    indirect=True,
)
@pytest.mark.ui
def test_access_control_tab_is_hidden_while_its_feature_flag_is_off(page):
    """Settings has no 'Access Control' tab for a platform admin, a maintainer or a project
    admin, the roles whose permissions would show it.

    The tab is hidden only while the features:accessControl flag is off. When the flag is
    turned on, this test fails by design and must be replaced with one that expects the tab
    for these roles."""
    sidebar = SettingsSidebarPage(page).open_with_config_and_permissions_loaded()
    sidebar.open_sidebar_item(SIDEBAR_ITEM_PROJECTS)
    ProjectManagementPage(page).should_be_open()

    sidebar.should_have_sidebar_items([SIDEBAR_ITEM_PROJECTS])
    sidebar.should_not_have_sidebar_items([SIDEBAR_ITEM_ACCESS_CONTROL])
