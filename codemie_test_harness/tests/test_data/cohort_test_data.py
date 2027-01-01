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

"""Test data for the cohort API tests: refusal texts, request rows and the lists that decide."""

from dataclasses import dataclass
from typing import Callable, Optional

from codemie_sdk import CodeMieClient
from codemie_sdk.models.cohort import (
    CohortCreateRequest,
    CohortDetail,
    CohortModelsRequest,
    CohortUpdateRequest,
)

from codemie_test_harness.tests.utils.base_utils import get_random_name
from codemie_test_harness.tests.utils.cohort_utils import RouterParts

# ── Cohort administration ─────────────────────────────────────────────────────

NAME_IN_USE_MESSAGE = "Cohort name already in use"
INVALID_COHORT_MESSAGE = "Invalid cohort request"
INVALID_MODELS_MESSAGE = "Invalid models request"
COHORT_NOT_FOUND_MESSAGE = "Cohort not found"
NO_USERS_DETAILS = "The selection resolves to no users"
TOO_MANY_ENTRIES_DETAILS = "The selection rule has too many entries; the maximum is"
UNKNOWN_USERS_DETAILS = "Unknown users"
UNSUPPORTED_ATTRIBUTE_MESSAGE = "Unsupported attribute"

# Half of the largest selection the platform accepts (COHORT_MAX_SELECTION, 10000 by default).
HALF_OF_MAX_SELECTION = 5000


def made_up_emails(count: int) -> list[str]:
    """E-mails no platform user has."""
    prefix = get_random_name()
    return [f"{prefix}-{number}@example.com" for number in range(count)]


@dataclass(frozen=True)
class InvalidCohort:
    """A creation the platform must refuse; ``name`` picks the name from the taken ones."""

    name: Callable[[str, str], str]
    has_member: bool
    status: int
    message: str
    details: str = ""


INVALID_COHORTS = {
    "custom_name_in_another_case": InvalidCohort(
        name=lambda custom, predefined: custom.upper(),
        has_member=True,
        status=409,
        message=NAME_IN_USE_MESSAGE,
    ),
    "predefined_name_in_another_case": InvalidCohort(
        name=lambda custom, predefined: predefined.swapcase(),
        has_member=True,
        status=409,
        message=NAME_IN_USE_MESSAGE,
    ),
    "empty_selection": InvalidCohort(
        name=lambda custom, predefined: get_random_name(),
        has_member=False,
        status=400,
        message=INVALID_COHORT_MESSAGE,
        details=NO_USERS_DETAILS,
    ),
}


@dataclass(frozen=True)
class PredefinedWrite:
    """A change of a predefined cohort the platform must refuse."""

    call: Callable[[CodeMieClient, str, str], object]
    message: str
    details: str


PREDEFINED_WRITES = {
    "edit": PredefinedWrite(
        # Only the current name is sent, so an accepted request would change nothing.
        call=lambda client, cohort_id, name: client.cohorts.update(
            cohort_id, CohortUpdateRequest(name=name)
        ),
        message=INVALID_COHORT_MESSAGE,
        details="Predefined cohorts cannot be edited",
    ),
    "delete": PredefinedWrite(
        call=lambda client, cohort_id, name: client.cohorts.delete(cohort_id),
        message="Cohort cannot be deleted",
        details="Predefined cohorts cannot be deleted",
    ),
}


@dataclass(frozen=True)
class InvalidModels:
    """A model assignment the platform must refuse.

    ``models``, ``default`` and ``details`` name models by key: ``A`` and ``B`` are regular
    models, ``cli_only`` cannot start a web chat and ``unknown`` is in no catalog.
    """

    models: list[str]
    default: Optional[str]
    details: str


INVALID_MODELS = {
    "empty_list": InvalidModels(
        [], None, "At least one model is required; use DELETE to clear the list"
    ),
    "no_default_model": InvalidModels(
        ["A"], None, "A default model is required; choose one of the selected models"
    ),
    "default_outside_the_list": InvalidModels(
        ["A"], "B", "The default model must be one of the selected models"
    ),
    "unknown_model": InvalidModels(["A", "unknown"], "A", "Unknown models: {unknown}"),
    "default_that_cannot_start_a_web_chat": InvalidModels(
        ["A", "cli_only"],
        "cli_only",
        "The default model '{cli_only}' is CLI only; choose a model available in web chat",
    ),
}

# Every cohort route, by name; each call names a real cohort, so an open route would answer.
COHORT_ROUTES: dict[str, Callable[[CodeMieClient, CohortDetail], object]] = {
    "list": lambda client, cohort: client.cohorts.list(),
    "read": lambda client, cohort: client.cohorts.get(cohort.id),
    "members": lambda client, cohort: client.cohorts.list_members(cohort.id),
    "by_user": lambda client, cohort: client.cohorts.list_for_user("user@example.com"),
    "users": lambda client, cohort: client.cohorts.list_users(),
    "values": lambda client, cohort: client.cohorts.list_values("country"),
    # An empty selection: were the route open, it would answer 400 and store nothing.
    "create": lambda client, cohort: client.cohorts.create(
        CohortCreateRequest(name=get_random_name())
    ),
    "edit": lambda client, cohort: client.cohorts.update(
        cohort.id, CohortUpdateRequest(name=get_random_name())
    ),
    "set_models": lambda client, cohort: client.cohorts.set_models(
        cohort.id,
        CohortModelsRequest(models=cohort.models[:1], default_model=cohort.models[0]),
    ),
    "clear_models": lambda client, cohort: client.cohorts.clear_models(cohort.id),
    "delete": lambda client, cohort: client.cohorts.delete(cohort.id),
}

# ── Model limits ──────────────────────────────────────────────────────────────

NO_COMMON_MODEL_MESSAGE = "Your cohorts' model lists have no model in common"
ALIGN_COHORTS_ACTION = "Ask an administrator to align the cohorts' model lists."
NO_USABLE_MODEL_MESSAGE = "None of your cohort's models can be used"
ALL_DEPRECATED_MESSAGE = "Your cohort's models are all deprecated"
UPDATE_COHORT_ACTION = "Ask an administrator to update your cohort's models."
NOT_ALLOWED_TEXT = "is not allowed"

# Known bugs: what the platform says instead of the messages above, as regular expressions of
# the whole text. A failed run or index keeps only the source of the refusal; the skill
# generator (status, message, details) answers a generic error.
REFUSAL_SOURCE_ONLY = "cohort"
GENERIC_SKILL_ERROR = (
    "500 Failed to generate skill details An unexpected error occurred .*"
)

# Why an assistant shows another model than its own.
COHORT_DEFAULT_REASON = (
    "The configured model is not allowed by your cohort. "
    "Your cohort's default model is used."
)


def not_allowed_by_cohort(model: str) -> str:
    return f"Model '{model}' is not allowed by your cohort"


def disabled_model(model: str) -> str:
    return f"Model '{model}' is disabled or no longer available"


def project_allows_no_models(project: str) -> str:
    return (
        f"Project '{project}' allows no models: "
        "every model on its list is disabled or no longer available"
    )


@dataclass(frozen=True)
class DecidingLists:
    """The project list and the override beside a cohort that allows A, and which model results."""

    expected: str
    project_list: Optional[str] = None
    override: Optional[str] = None


DECIDING_LISTS = {
    "cohort_alone": DecidingLists("A"),
    "project_list_before_cohort": DecidingLists("B", project_list="B"),
    "override_before_project_list": DecidingLists("C", project_list="B", override="C"),
    "override_before_cohort": DecidingLists("C", override="C"),
}


@dataclass(frozen=True)
class RefusedCreation:
    """An assistant creation the deciding list refuses, beside a cohort that allows A."""

    refused: str
    allowed: str
    message: str
    details: str
    project_list: Optional[str] = None
    override: Optional[str] = None


REFUSED_CREATIONS = {
    "cohort": RefusedCreation(
        refused="B",
        allowed="A",
        message="Model '{refused}' is not allowed by your cohort",
        details="Available models: {allowed}",
    ),
    "project_list": RefusedCreation(
        refused="A",
        allowed="B",
        message="Model '{refused}' is not allowed for project '{project}'",
        details="Model '{refused}' is not allowed. Available models: {allowed}",
        project_list="B",
    ),
    "override": RefusedCreation(
        refused="A",
        allowed="C",
        message=(
            "Model '{refused}' is not in your personal model list "
            "for project '{project}'"
        ),
        details="Available models: {allowed}",
        project_list="B",
        override="C",
    ),
}


@dataclass(frozen=True)
class RefusedRouter:
    """What a cohort lists beside a regular model, and which of the router's models it lacks."""

    listed: Callable[[RouterParts], list[str]]
    missing: Callable[[RouterParts], list[str]]


REFUSED_ROUTERS = {
    "router_name_only": RefusedRouter(
        listed=lambda router: [router.name],
        missing=lambda router: [*router.tiers, f"{router.classifier} (classifier)"],
    ),
    "without_the_classifier": RefusedRouter(
        listed=lambda router: [router.name, *router.tiers],
        missing=lambda router: [f"{router.classifier} (classifier)"],
    ),
}


@dataclass(frozen=True)
class ReplacementOrder:
    """Defaults around an assistant on C, which the cohort leaves out; ``P`` is the platform default."""

    project_default: str
    cohort: list[str]
    cohort_default: str
    expected: str


REPLACEMENT_ORDER = {
    "project_default": ReplacementOrder("A", ["A", "B", "P"], "B", "A"),
    "platform_default": ReplacementOrder("C", ["A", "B", "P"], "B", "P"),
    # B, not A: the first allowed model of the catalog would be A.
    "cohort_default": ReplacementOrder("C", ["A", "B"], "B", "B"),
}

# A tiny public repository: three short text files.
PUBLIC_REPOSITORY_PATH = "octocat/Spoon-Knife"
PUBLIC_REPOSITORY_BRANCH = "main"

SKILL_REQUEST = "A skill that turns meeting notes into a short list of action items"
