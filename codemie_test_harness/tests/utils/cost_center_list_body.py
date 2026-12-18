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

"""Read the body of the cost center list request.

``GET /v1/admin/cost-centers?include_budgets=true`` answers ``{"data": [...], "pagination":
{...}}``; an item with budgets has a ``budgets`` list of one entry per budget category and
reset period (limits summed over the linked projects) and a ``projects_without_budget`` count.
"""


def list_item(body: dict, cost_center_id) -> dict:
    """The item of a list body with this cost center id; raises StopIteration when absent."""
    return next(i for i in body["data"] if i["id"] == str(cost_center_id))


def budget_entries_by_key(item: dict) -> dict[tuple[str, str], dict]:
    """The item's ``budgets`` by (budget_category, budget_duration), never by position."""
    return {(b["budget_category"], b["budget_duration"]): b for b in item["budgets"]}
