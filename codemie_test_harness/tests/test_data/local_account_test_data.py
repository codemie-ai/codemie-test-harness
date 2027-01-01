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

"""Accounts and e-mail changes for the local-auth account tests."""

import secrets
from dataclasses import dataclass
from typing import Callable

from codemie_test_harness.tests.utils.user_lifecycle_utils import user_email


@dataclass(frozen=True)
class LocalAccount:
    """Sign-in data of an account that does not exist yet."""

    email: str
    username: str
    password: str


def new_local_account() -> LocalAccount:
    """A unique account; its password has every character class and is well above the minimum length."""
    email = user_email("local")
    return LocalAccount(
        email=email,
        username=email.split("@")[0],
        password=f"Aa1!{secrets.token_urlsafe(16)}",
    )


@dataclass(frozen=True)
class EmailChange:
    """A change of a user's own e-mail and the personal project the user must have after it."""

    label: str
    new_email: Callable[[str], str]
    personal_project: Callable[[str, str], str]  # (old e-mail, new e-mail) -> name


def _local_part_upper(email: str) -> str:
    """The same address with an upper-case local part (the backend lower-cases the domain)."""
    local_part, domain = email.split("@")
    return f"{local_part.upper()}@{domain}"


EMAIL_CHANGES = [
    EmailChange(
        label="different_address",
        new_email=lambda _: user_email("renamed"),
        personal_project=lambda old, new: new,
    ),
    EmailChange(
        label="same_address_in_other_letter_case",
        new_email=_local_part_upper,
        personal_project=lambda old, new: old,
    ),
]
