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

"""UI test: "View analytics" of a project without a budget opens the current month.

With no budget there is no budget period to open, so the Overview's "View analytics"
button opens Analytics from the first of the current month, 00:00 in the browser's time
zone, with no end date (the period runs up to now) and no time period preset.
"""

import pytest

from codemie_test_harness.tests.ui.pageobject.administration.project_details_page import (
    ProjectDetailsPage,
)


# @case view-analytics-no-budget-period_TC_001
@pytest.mark.project
@pytest.mark.ui
def test_view_analytics_without_budget_opens_from_local_month_start(page, project):
    test_project = project()

    details_page = ProjectDetailsPage(page)
    details_page.navigate_to(test_project.name)

    analytics_page = details_page.click_view_analytics()
    analytics_page.should_open_from_local_month_start_for_project(test_project.name)
