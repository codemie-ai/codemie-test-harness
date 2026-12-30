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

"""Cohort utilities.

Wrapper over the cohort administration calls plus what the cohort tests share: creating a
cohort that is ready to use and deleting it afterwards, picking the models a cohort is
limited to, and reading the models a user is offered.

Limits apply to real people as soon as models are assigned, so models go only to an own
custom cohort that holds nothing but fresh test users. A cohort built from Enrichment
filters may hold real people and never gets models.
"""

import re
from dataclasses import dataclass
from typing import Iterable, NamedTuple, Optional

import pytest
from codemie_sdk import CodeMieClient
from codemie_sdk.models.cohort import (
    Cohort,
    CohortCreateRequest,
    CohortDetail,
    CohortMember,
    CohortModelsRequest,
    CohortModelsResponse,
    CohortStatus,
    CohortStatusResponse,
    CohortType,
    CohortUpdateRequest,
    EnrichmentUser,
)
from codemie_sdk.models.llm import LLMModel, ModelStatus
from hamcrest import assert_that, equal_to, greater_than_or_equal_to, is_, not_none
from requests import HTTPError

from codemie_test_harness.tests.utils.base_utils import (
    BaseUtils,
    get_random_name,
    poll_until,
)
from codemie_test_harness.tests.utils.lite_llm_model_utils import (
    DISPOSABLE_MODEL_NAME_PREFIX,
)
from codemie_test_harness.tests.utils.llm_model_status_utils import (
    AUTOTEST_MODEL_LABEL_SUFFIX,
)
from codemie_test_harness.tests.utils.logger_util import setup_logger
from codemie_test_harness.tests.utils.user_model_override_utils import (
    UserModelOverrideUtils,
    pick_override_models,
)

logger = setup_logger(__name__)

# Largest page the cohort, member and user lists accept.
COHORT_PAGE_SIZE = 100

# A cohort of a few users is ready within a second or two; the bound only stops a hung build.
COHORT_READY_TIMEOUT = 60

# What an attribute reads when the members hold different values (backend cohort_service.MIXED).
MIXED = "Mixed"

COHORT_ATTRIBUTES = ("country", "job_title", "primary_skill", "job_title_group")


class AttributeValue(NamedTuple):
    """One value of an Enrichment attribute, usable as a filter."""

    attribute: str
    value: str

    @property
    def as_filter(self) -> dict[str, list[str]]:
        return {self.attribute: [self.value]}


class CohortUtils(BaseUtils):
    """Cohort calls made as the wrapped client, a platform admin."""

    # ── Cohorts ───────────────────────────────────────────────────────────────

    def is_enabled(self) -> bool:
        """Whether the Cohorts feature is on, as the cohort list reports it."""
        return self.client.cohorts.list(per_page=1).model_enforcement_enabled

    def send_create(
        self,
        name: Optional[str] = None,
        chosen: Iterable[str] = (),
        filters: Optional[dict[str, list[str]]] = None,
        exceptions: Iterable[str] = (),
    ) -> CohortStatusResponse:
        """Create a cohort and return the answer at once, while it is still being filled."""
        return self.client.cohorts.create(
            CohortCreateRequest(
                name=name or get_random_name(),
                filters=filters or {},
                exceptions=list(exceptions),
                chosen_ids=list(chosen),
            )
        )

    def wait_until_ready(self, cohort_id: str) -> CohortDetail:
        """Poll the cohort until its members are written; fails when it does not get Ready."""
        cohort = poll_until(
            lambda: self.client.cohorts.get(cohort_id),
            lambda read: read.status != CohortStatus.CREATING.value,
            timeout=COHORT_READY_TIMEOUT,
        )
        assert_that(
            cohort.status,
            equal_to(CohortStatus.READY.value),
            f"cohort {cohort.name} must be Ready; reason: {cohort.failure_reason}",
        )
        return cohort

    def get(self, cohort_id: str) -> CohortDetail:
        return self.client.cohorts.get(cohort_id)

    def edit(
        self,
        cohort_id: str,
        name: Optional[str] = None,
        add: Iterable[str] = (),
        remove: Iterable[str] = (),
    ) -> CohortStatusResponse:
        """Add and remove members, and rename the cohort when a name is given, in one request."""
        return self.client.cohorts.update(
            cohort_id,
            CohortUpdateRequest(
                name=name, chosen_ids=list(add), exceptions=list(remove)
            ),
        )

    def set_models(
        self, cohort_id: str, models: list[str], default_model: Optional[str] = None
    ) -> CohortModelsResponse:
        """Limit the members to the models; ``default_model`` None is sent as no default."""
        return self.client.cohorts.set_models(
            cohort_id, CohortModelsRequest(models=models, default_model=default_model)
        )

    def clear_models(self, cohort_id: str) -> None:
        self.client.cohorts.clear_models(cohort_id)

    def delete(self, cohort_id: str) -> None:
        self.client.cohorts.delete(cohort_id)

    def delete_quietly(self, cohort_id: str) -> None:
        """Delete the cohort; one that is already gone is fine, any other failure is logged."""
        try:
            self.delete(cohort_id)
        except HTTPError as error:
            if error.response.status_code != 404:
                logger.error(f"Failed to delete cohort {cohort_id}: {error}")
        except Exception as error:
            logger.error(f"Failed to delete cohort {cohort_id}: {error}")

    def list_all(self, **filters) -> list[Cohort]:
        """Every cohort of the filtered list (the arguments of ``client.cohorts.list``)."""
        return self._all_pages(
            lambda page: self.client.cohorts.list(
                page=page, per_page=COHORT_PAGE_SIZE, **filters
            )
        )

    def custom_ids_by_name(self, name: str) -> list[str]:
        """Ids of the custom cohorts with this name, in any letter case."""
        return [
            cohort.id
            for cohort in self.list_all(q=name, type=CohortType.CUSTOM.value)
            if cohort.name.lower() == name.lower()
        ]

    def list_all_members(self, cohort_id: str) -> list[CohortMember]:
        return self._all_pages(
            lambda page: self.client.cohorts.list_members(
                cohort_id, page=page, per_page=COHORT_PAGE_SIZE
            )
        )

    @staticmethod
    def _all_pages(fetch) -> list:
        items, page = [], 0
        while True:
            listed = fetch(page)
            items.extend(listed.items)
            if not listed.items or len(items) >= listed.total:
                return items
            page += 1

    # ── Enrichment data the filters use ───────────────────────────────────────

    def enriched_users(self) -> list[EnrichmentUser]:
        """A page of users who have a country, the sample the filter tests take values from."""
        countries = self.client.cohorts.list_values("country").values
        return self.client.cohorts.list_users(
            country=countries, per_page=COHORT_PAGE_SIZE
        ).items

    def predefined_cohort(self, attribute: str, value: str) -> Optional[Cohort]:
        """The predefined cohort of one attribute value, None when there is none."""
        return next(
            (
                cohort
                for cohort in self.list_all(q=value, type=CohortType.PREDEFINED.value)
                if cohort.name == value and cohort.attributes.get(attribute) == value
            ),
            None,
        )

    def small_filter(self, at_least: int = 2, at_most: int = 50) -> AttributeValue:
        """A filter that matches between `at_least` and `at_most` platform users.

        Taken from the predefined cohorts, which carry their size, and confirmed on the user
        list: a predefined cohort also counts people who never signed in.
        """
        candidates = (
            AttributeValue(attribute, cohort.name)
            for cohort in self.client.cohorts.list(
                type=CohortType.PREDEFINED.value, per_page=COHORT_PAGE_SIZE
            ).items
            if at_least <= cohort.member_count <= at_most
            for attribute in COHORT_ATTRIBUTES
            if cohort.attributes.get(attribute) == cohort.name
        )
        found = next(
            (
                candidate
                for candidate in candidates
                if at_least
                <= self.client.cohorts.list_users(
                    per_page=1, **candidate.as_filter
                ).total
                <= at_most
            ),
            None,
        )
        assert_that(
            found,
            is_(not_none()),
            f"the stand needs an Enrichment value held by {at_least} to {at_most} users",
        )
        return found


class CohortFactory:
    """Creates ready custom cohorts and deletes them on ``delete_all``.

    Calling it returns the cohort as stored. Pass ``models`` only for fresh test users.
    """

    def __init__(self, cohort_utils: CohortUtils):
        self._utils = cohort_utils
        self._ids: list[str] = []

    def __call__(
        self,
        members: Iterable[str],
        models: Optional[list[str]] = None,
        default_model: Optional[str] = None,
        name: Optional[str] = None,
    ) -> CohortDetail:
        """A cohort of the users with these e-mails, limited to ``models`` when given.

        The first model is the default unless ``default_model`` names another.
        """
        created = self.track(self._utils.send_create(name=name, chosen=members))
        ready = self._utils.wait_until_ready(created.id)
        if not models:
            return ready
        self._utils.set_models(created.id, models, default_model or models[0])
        return self._utils.get(created.id)

    def track(self, created: CohortStatusResponse) -> CohortStatusResponse:
        """Delete a cohort the test created itself, too; returns it unchanged."""
        self._ids.append(created.id)
        return created

    def delete_all(self) -> None:
        for cohort_id in reversed(self._ids):
            self._utils.delete_quietly(cohort_id)


# ── Models ────────────────────────────────────────────────────────────────────


def pick_cohort_models(count: int, *clients: CodeMieClient) -> list[str]:
    """Base names of cheap enabled chat models every client sees, in catalog order.

    Never the platform default, a router or a model whose status other tests change. The
    catalog order makes the last one tell a cohort default from "the first allowed model".
    """
    picked = pick_override_models(count, *clients)
    assert_that(
        len(picked),
        greater_than_or_equal_to(count),
        f"the stand needs {count} regular enabled chat models",
    )
    catalog = offered_models(clients[0])
    return sorted(picked, key=catalog.index)


def pick_cli_only_model(client: CodeMieClient) -> str:
    """Base name of an enabled model that web chat cannot start on."""
    name = next(
        (
            model.base_name
            for model in client.llms.list(include_all=True)
            if model.forbidden_for_web
            and model.enabled
            and not model.is_router
            and model.status in (None, ModelStatus.ENABLED)
        ),
        None,
    )
    assert_that(name, is_(not_none()), "the stand needs a model that is CLI only")
    return name


@dataclass(frozen=True)
class RouterParts:
    """A router and the models it calls."""

    name: str
    tiers: list[str]
    classifier: str

    @property
    def called(self) -> list[str]:
        return [*self.tiers, self.classifier]


def pick_router(client: CodeMieClient) -> RouterParts:
    """An enabled router whose classifier is not one of its tiers."""
    routers = (
        RouterParts(
            name=model.base_name,
            tiers=list(dict.fromkeys(tier.model for tier in model.tiers.values())),
            classifier=model.classifier_model,
        )
        for model in client.llms.list()
        if model.is_router and model.enabled and model.tiers and model.classifier_model
    )
    router = next((r for r in routers if r.classifier not in r.tiers), None)
    assert_that(
        router,
        is_(not_none()),
        "the stand needs a router whose classifier is not one of its tiers",
    )
    return router


def offered_models(client: CodeMieClient, project: Optional[str] = None) -> list[str]:
    """Base names of the models the user behind the client is offered, in a project or without one."""
    models = client.llms.list_for_project(project) if project else client.llms.list()
    return [model.base_name for model in models]


def lasting_models(models: list[LLMModel]) -> list[str]:
    """Base names without the models other tests add, remove or disable while this one runs.

    For comparing two full lists read at different moments.
    """
    return [
        model.base_name
        for model in models
        if not (model.label or "").endswith(AUTOTEST_MODEL_LABEL_SUFFIX)
        and not model.base_name.startswith(DISPOSABLE_MODEL_NAME_PREFIX)
    ]


def full_list_of(client: CodeMieClient) -> list[str]:
    """``lasting_models`` of the list the user behind the client is offered."""
    return lasting_models(client.llms.list())


@dataclass
class CohortProject:
    """A project one cohort member belongs to, with the lists that may decide there."""

    name: str
    member_id: str
    admin: UserModelOverrideUtils

    def set_lists(
        self,
        project_list: Optional[list[str]] = None,
        override: Optional[list[str]] = None,
    ) -> None:
        """Set the project's model list and the member's override; None leaves one unset.

        The first model of each list is its default.
        """
        if project_list:
            self.admin.restrict_project_models(self.name, project_list, project_list[0])
        if override:
            self.admin.set_override(self.name, self.member_id, override, override[0])


# ── Refusals ──────────────────────────────────────────────────────────────────

# For xfail(raises=...): the request that must be refused was accepted. The text keeps out a
# test timeout, which raises the same exception type.
NOT_REFUSED = pytest.RaisesExc(pytest.fail.Exception, match="DID NOT RAISE")


def failed_check_of(text: str) -> pytest.RaisesExc:
    """For xfail(raises=...): the failed assertion that names ``text``, and no other one."""
    return pytest.RaisesExc(AssertionError, match=re.escape(text))


def wrong_text_instead_of(expected: str, observed: str) -> pytest.RaisesExc:
    """For xfail(raises=...): ``contains_string(expected)`` failed on the text the known bug gives.

    ``observed`` is a regular expression for that whole text, so the same check failing on
    another text, or on none, is a real failure.
    """
    return pytest.RaisesExc(
        AssertionError,
        match=re.compile(
            rf"{re.escape(expected)}.*\n\s*but: was '(?:{observed})'\s*\Z", re.DOTALL
        ),
    )


class Refusal(NamedTuple):
    """What the platform answered to a refused request."""

    status: int
    message: str
    details: object


def refusal_of(error: HTTPError) -> Refusal:
    """The status, message and details of a CodeMie error answer."""
    body = error.response.json().get("error", {})
    return Refusal(
        error.response.status_code, body.get("message", ""), body.get("details", "")
    )
