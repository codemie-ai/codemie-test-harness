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

"""UI test data for the Cohorts management pages: texts, model labels and rewritten states."""

from dataclasses import dataclass
from typing import NamedTuple

COHORTS_SIDEBAR_ITEM = "Cohorts management"

# What an attribute or the models of a cohort read when there is no value.
NO_VALUE = "-"
NO_RESTRICTION = "No restriction"
PENDING = "Pending"

ATTRIBUTE_COLUMNS = ("Country", "Job title", "Primary skill", "Job title group")

CUSTOM_COHORT_ACTIONS = ["View", "Edit Cohort", "Assign models", "Delete cohort"]
PREDEFINED_COHORT_ACTIONS = ["View", "Assign models"]
FAILED_COHORT_ACTIONS = ["View", "Delete cohort"]

PAGE_SIZES = ["10 items", "20 items", "50 items", "100 items"]
# Rows per page the list and the user table open with.
DEFAULT_PAGE_SIZE = 20

NAME_IN_USE_ERROR = "Cohort name already in use: A cohort with this name already exists"
NO_MEMBERS_TEXT = "A cohort needs at least one member."
EMPTY_MODELS_ERROR = "Select at least one model. An empty list cannot be saved."
PREDEFINED_NOT_EDITABLE = "Predefined cohorts cannot be edited."
MEMBERS_FOLLOW_ENRICHMENT = "Members follow Enrichment automatically"

LEAVE_CREATE_MESSAGE = (
    "You have not created this cohort yet. Discard it before leaving?"
)

# Rules and worked example of the Overview tab.
MODEL_RULES = (
    "Models disabled on the platform are never allowed.",
    "In a project, the person's own model override decides. "
    "Without one, the project allowed-models list decides.",
    "The cohort models list decides everywhere else, "
    "and in projects that have neither.",
    "A person in several cohorts may use only the intersection: "
    "the models allowed in every one of their cohorts.",
    "A cohort with no models assigned places no restriction on that person.",
    "Cohort A allows Haiku and Sonnet. Cohort B allows Sonnet and Opus.",
    "A person in both cohorts may use: Sonnet.",
)

CREATION_FAILURE_REASON = "Creation failed (ValueError)"


@dataclass(frozen=True)
class ErrorAnswer:
    """An error the browser gets instead of the platform's answer."""

    status: int
    message: str
    details: str

    @property
    def body(self) -> dict:
        return {"error": {"message": self.message, "details": self.details}}

    @property
    def shown_as(self) -> str:
        return f"{self.message}: {self.details}"


LOAD_FAILURE = ErrorAnswer(500, "Failed to load", "simulated")
SAVE_FAILURE = ErrorAnswer(500, "Failed to save models", "simulated")


@dataclass(frozen=True)
class OrphanedAssignment:
    """Models left on a predefined value nobody holds; it exists only in a rewritten answer."""

    id: str = "orphan-autotest"
    attribute: str = "country"
    attribute_label: str = "Country"
    value: str = "Atlantis"
    models: tuple[str, ...] = ("model-one", "model-two")

    @property
    def body(self) -> dict:
        return {
            "id": self.id,
            "attribute": self.attribute,
            "value": self.value,
            "models": list(self.models),
            "default_model": self.models[0],
        }

    @property
    def shown_as(self) -> str:
        return f"{self.attribute_label}: {self.value} — {', '.join(self.models)}"


class CohortModel(NamedTuple):
    """A model by the name the API takes and the label the pages show."""

    name: str
    label: str
