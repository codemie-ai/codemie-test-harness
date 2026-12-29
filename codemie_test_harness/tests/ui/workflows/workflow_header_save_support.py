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

"""Helpers for the header Save tests of the workflow editor."""

from playwright.sync_api import Page

from codemie_test_harness.tests.ui.pageobject.workflows.create_workflow_page import (
    CreateWorkflowPage,
)
from codemie_test_harness.tests.ui.pageobject.workflows.workflows_page import (
    WorkflowsPage,
)
from codemie_test_harness.tests.ui.pageobject.workflows.workflow_config_panel import (
    WorkflowConfigPanel,
)


def open_new_editor(page: Page) -> CreateWorkflowPage:
    """Open the new-workflow editor and wait for it to load."""
    create_page = CreateWorkflowPage(page)
    create_page.navigate_to()
    create_page.should_be_on_create_workflow_page()
    return create_page


def type_name_in_open_panel(editor_page, name: str) -> WorkflowConfigPanel:
    """Open the Workflow Config panel on its Basic tab and type ``name`` into Name.

    The panel's own Save is not clicked: the name stays an unsaved panel input.
    """
    config_panel = editor_page.open_workflow_config_panel()
    config_panel.switch_to_basic_tab()
    config_panel.fill_name(name)
    config_panel.should_have_name_field_value(name)
    return config_panel


def leave_editor_for_my_workflows(page: Page) -> WorkflowsPage:
    """Leave a dirty editor for 'My Workflows', accepting the browser's leave-page prompt."""

    def _accept_leave_page(dialog):
        if dialog.type == "beforeunload":
            dialog.accept()
        else:
            dialog.dismiss()

    page.on("dialog", _accept_leave_page)
    try:
        workflows_page = WorkflowsPage(page).open_my_workflows()
    finally:
        page.remove_listener("dialog", _accept_leave_page)
    return workflows_page


def search_my_workflows(page: Page, name: str):
    """Open 'My Workflows' and search the list for ``name``."""
    workflows_page = WorkflowsPage(page).open_my_workflows()
    workflows_page.search_workflows(name)
    return workflows_page
