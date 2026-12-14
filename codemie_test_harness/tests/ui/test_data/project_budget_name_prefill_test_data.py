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

"""Test data for the Create Budget Name prefill from a project's Overview."""

from codemie_test_harness.tests.utils.base_utils import get_random_name

# The Name input holds at most this many characters of the project name
# (project.name.slice(0, 100) in the Overview; the form's own limit is 100).
BUDGET_NAME_MAX_LENGTH = 100

# Longer than the limit, so the prefill must cut the project name.
LONG_PROJECT_NAME_LENGTH = 120


def long_project_name() -> str:
    """A project name of LONG_PROJECT_NAME_LENGTH characters.

    It starts with a unique autotest name, so the first BUDGET_NAME_MAX_LENGTH characters (the
    expected prefill) still tell this run's project from any other.
    """
    unique_prefix = f"{get_random_name()}-"
    padding = "x" * (LONG_PROJECT_NAME_LENGTH - len(unique_prefix))
    return unique_prefix + padding


def edited_budget_name() -> str:
    """A unique budget name a test types over the prefilled one."""
    return f"{get_random_name()}-budget"
