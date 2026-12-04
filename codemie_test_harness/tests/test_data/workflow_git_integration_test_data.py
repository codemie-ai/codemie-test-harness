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

from codemie_test_harness.tests.enums.tools import GitTool

# Git tools of an inline workflow assistant that the save-time integration check covers.
# The second name is the tool's registered name; GitTool.CREATE_PR_CHANGES_COMMENT spells
# it differently, so it is not used here.
GIT_PR_TOOL_NAMES = (GitTool.GET_PR_CHANGES.value, "create_pr_change_comment")
