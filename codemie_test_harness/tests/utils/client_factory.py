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

"""Client factory utilities for tests."""

from typing import Optional
import pytest
import requests
from codemie_sdk import CodeMieClient
from codemie_test_harness.tests.utils.credentials_manager import CredentialsManager
from codemie_test_harness.tests.utils.env_resolver import EnvironmentResolver


class _LocalAuthClient(CodeMieClient):
    """``CodeMieClient`` forced onto the SDK's local-auth branch.

    ``CodeMieClient`` decides local-auth vs. Keycloak purely from the domain string
    (``localhost`` / ``127.0.0.1`` / ``0.0.0.0`` / ``192.168``), not from whether a
    Keycloak realm is actually configured. An OSS-standalone backend (local IdP only,
    via ``/v1/local-auth/login``) is reached at a real hostname and would otherwise
    fall into the Keycloak branch and fail before it ever tries to log in.
    ``get_client()`` selects this subclass on every local-IdP stand.
    """

    @staticmethod
    def _is_localhost_domain(domain: str) -> bool:
        return True


def sign_in(username: str, password: str) -> CodeMieClient:
    """Sign in and return the client; a refused sign-in raises ``requests.HTTPError``.

    The login is chosen by domain: local-auth via `_LocalAuthClient` on localhost and OSS
    standalone (local IdP), Keycloak on every other stand.
    """
    client_cls = (
        _LocalAuthClient if EnvironmentResolver.uses_local_auth() else CodeMieClient
    )
    return client_cls(
        auth_server_url=CredentialsManager.get_parameter("AUTH_SERVER_URL", ""),
        auth_client_id=CredentialsManager.get_parameter("AUTH_CLIENT_ID", ""),
        auth_client_secret=CredentialsManager.get_parameter("AUTH_CLIENT_SECRET", ""),
        auth_realm_name=CredentialsManager.get_parameter("AUTH_REALM_NAME", ""),
        codemie_api_domain=CredentialsManager.get_parameter("CODEMIE_API_DOMAIN"),
        verify_ssl=CredentialsManager.get_parameter("VERIFY_SSL", "false").lower()
        == "true",
        username=username,
        password=password,
    )


def sign_in_or_fail(username: str, password: str, what: str) -> CodeMieClient:
    """`sign_in` for a test whose subject is the sign-in itself.

    A refusal fails that one test with `what`, the status and the server's answer, while
    `get_client` stops the whole session on it, as it means wrong settings there.
    """
    try:
        return sign_in(username, password)
    except requests.HTTPError as error:
        raise AssertionError(
            f"{what} was refused: HTTP {error.response.status_code} "
            f"{error.response.text[:300]}"
        ) from error


def get_client(
    username: Optional[str] = None,
    password: Optional[str] = None,
):
    """Create a test client instance.

    The login is chosen by domain, like the user-lifecycle helper
    (`get_user_lifecycle_utils`); see `sign_in`.
    """
    try:
        return sign_in(
            username or CredentialsManager.get_parameter("AUTH_USERNAME"),
            password or CredentialsManager.get_parameter("AUTH_PASSWORD"),
        )
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else None
        if status == 404:
            pytest.exit(
                "Authentication failed: local-auth feature is not enabled on the backend "
                "(got 404 from /v1/local-auth/login). "
                "Check your configuration — the backend may not support local authentication.",
                returncode=3,
            )
        if status == 401:
            username_val = username or CredentialsManager.get_parameter("AUTH_USERNAME")
            pytest.exit(
                f"Authentication failed: invalid credentials (got 401 from /v1/local-auth/login). "
                f"Ensure that user '{username_val}' exists in the database and the password is correct.",
                returncode=3,
            )
        raise
