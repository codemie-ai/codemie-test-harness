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

"""The Budgets cell of the cost center and project tables, as text.

The cell (BudgetSpendCell in the UI) is a 'Total' line followed by one line per budget
category that exists, in the order Platform, CLI, Premium models. A line reads
'<label> <spend> / <hard limit>'; the spend is '-' while it is unknown, and the hard limit is
written en-US with two decimals. The lines hold no element a test could address, so a cell
is checked as one text.
"""

import re
from dataclasses import dataclass

from codemie_test_harness.tests.ui.utils.money import format_money

NO_SPEND = "-"
TOTAL_LABEL = "Total"


@dataclass(frozen=True)
class BudgetLine:
    """One line of a Budgets cell: its label and the hard limit it shows."""

    label: str
    hard_limit: float
    spend: str = NO_SPEND


def budget_cell_pattern(lines: list[BudgetLine]) -> re.Pattern[str]:
    """A pattern matching the text of a Budgets cell that holds exactly these lines, in order.

    The text of the cell is its labels and values with no separator between the elements,
    so the pattern allows any whitespace between the parts and nothing outside the lines:
    a line the cell shows besides these, or a missing one, does not match.
    """
    parts = [
        rf"{re.escape(line.label)}\s*{re.escape(line.spend)}\s*/\s*"
        rf"{re.escape(format_money(line.hard_limit))}"
        for line in lines
    ]
    return re.compile(r"^\s*" + r"\s*".join(parts) + r"\s*$")
