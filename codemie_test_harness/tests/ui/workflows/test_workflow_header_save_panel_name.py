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

"""Header Save of the workflow editor applies the name typed in the open Workflow Config panel.

catches: the header Save validating before it applies the panel's unsaved name (a valid name reported missing, an Unsaved Changes prompt or a second create request).
"""

import re

import pytest
from hamcrest import assert_that, empty, equal_to, has_length
from playwright.sync_api import expect

from codemie_test_harness.tests.ui.pageobject.components.unsaved_changes_dialog import (
    UnsavedPanelChangesDialog,
)
from codemie_test_harness.tests.ui.workflows.workflow_header_save_support import (
    leave_editor_for_my_workflows,
    open_new_editor,
    search_my_workflows,
    type_name_in_open_panel,
)
from codemie_test_harness.tests.test_data.workflow_validation_messages import (
    WORKFLOW_MUST_HAVE_STATE,
)

NO_WORKFLOWS_FOUND = "No workflows found."
CREATED_URL = re.compile(r"/workflows/all")


# @case workflow-header-save_TC_001
# TC-001 coverage: steps 1-6
@pytest.mark.workflow
@pytest.mark.ui
def test_header_save_creates_one_workflow_with_name_typed_in_open_panel(
    page, workflow_utils, workflow_names
):
    """Header Save with an example workflow and a name typed in the open panel sends one create
    request, shows no Unsaved Changes prompt and creates exactly one workflow with that name."""
    name = workflow_names()
    assert_that(workflow_utils.find_workflows_by_name(name), empty())
    unsaved_dialog = UnsavedPanelChangesDialog(page)

    # Step 1: new editor with the default nodes
    create_page = open_new_editor(page)
    create_page.should_have_canvas_visible()
    expect(create_page.workflow_config_panel.config_panel).to_have_count(0)

    # Step 2: Load Example puts the example states on the canvas without a prompt
    create_page.load_example_button.click()
    create_page.should_have_generated_nodes()
    unsaved_dialog.should_not_be_visible()

    # Step 3: the name is typed in the open panel and not saved with the panel's own Save
    config_panel = type_name_in_open_panel(create_page, name)
    config_panel.should_have_name_field_value(name)

    # Step 4: one click on the header Save creates the workflow, with no prompt
    create_page.start_recording_create_requests()
    unsaved_dialog.start_watching()
    create_page.click_save()
    expect(page).to_have_url(CREATED_URL)
    unsaved_dialog.should_not_be_visible()

    # Step 5: one create request was sent and the server holds the typed name once
    create_page.should_have_sent_create_requests(1)
    unsaved_dialog.should_never_have_been_shown()
    created = workflow_utils.find_workflows_by_name(name)
    assert_that(created, has_length(1))
    assert_that(created[0].name, equal_to(name))

    # Step 6: the list shows exactly one card with the name
    search_my_workflows(page, name)
    expect(page.get_by_text(name, exact=True)).to_have_count(1)


# @case workflow-header-save_TC_007
# TC-007 coverage: steps 1-5
@pytest.mark.workflow
@pytest.mark.ui
def test_double_click_on_header_save_creates_one_workflow(
    page, workflow_utils, workflow_names
):
    """Two quick clicks on the header Save send one create request and create one workflow."""
    name = workflow_names()
    assert_that(workflow_utils.find_workflows_by_name(name), empty())
    unsaved_dialog = UnsavedPanelChangesDialog(page)

    # Step 1: new editor with the example workflow on the canvas
    create_page = open_new_editor(page)
    create_page.load_example_button.click()
    create_page.should_have_generated_nodes()

    # Step 2: the name is typed in the open panel
    config_panel = type_name_in_open_panel(create_page, name)
    config_panel.should_have_name_field_value(name)

    # Step 3: the double click saves without a prompt
    create_page.start_recording_create_requests()
    unsaved_dialog.start_watching()
    create_page.double_click_save()
    expect(page).to_have_url(CREATED_URL)
    unsaved_dialog.should_not_be_visible()

    # Step 4: exactly one create request was sent
    create_page.should_have_sent_create_requests(1)
    unsaved_dialog.should_never_have_been_shown()

    # Step 5: the server and the list hold exactly one workflow with the name
    created = workflow_utils.find_workflows_by_name(name)
    assert_that(created, has_length(1))
    assert_that(created[0].name, equal_to(name))
    search_my_workflows(page, name)
    expect(page.get_by_text(name, exact=True)).to_have_count(1)


# @case workflow-header-save_TC_002
# TC-002 coverage: steps 1-5
@pytest.mark.workflow
@pytest.mark.ui
def test_first_header_save_with_only_start_and_end_shows_missing_state_error(
    page, workflow_utils, workflow_names
):
    """The first header Save with a name in the open panel and no states shows the missing-state
    error, no Unsaved Changes prompt, and creates no workflow."""
    name = workflow_names()
    assert_that(workflow_utils.find_workflows_by_name(name), empty())
    unsaved_dialog = UnsavedPanelChangesDialog(page)

    # Step 1: new editor with only the default Start and End nodes
    create_page = open_new_editor(page)
    create_page.should_have_canvas_visible()
    expect(create_page.non_default_canvas_nodes).to_have_count(0)

    # Step 2: the name is typed in the open panel
    config_panel = type_name_in_open_panel(create_page, name)
    expect(config_panel.config_panel).to_be_visible()
    config_panel.should_have_name_field_value(name)

    # Step 3: the first Save click shows the server's missing-state error
    unsaved_dialog.start_watching()
    create_page.click_save()
    create_page.toast.should_show_error_text(WORKFLOW_MUST_HAVE_STATE)

    # Step 4: no Unsaved Changes prompt, at any time since the click
    unsaved_dialog.should_not_be_visible()
    unsaved_dialog.should_never_have_been_shown()

    # Step 5: leaving the editor, the list has no workflow with the name
    workflows_page = leave_editor_for_my_workflows(page)
    workflows_page.search_workflows(name)
    expect(page.get_by_text(NO_WORKFLOWS_FOUND)).to_be_visible()
    assert_that(workflow_utils.find_workflows_by_name(name), empty())
