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

"""Preview-stand mode of the CodeMie CLI agent specs (``CLI_STAND=preview``).

The default stand is the local one: a local gateway in front of the backend and LiteLLM, a
Keycloak/local-auth SDK client and a JWT stored for the CLI. The preview stand is a deployed,
non-production CodeMie that only accepts a browser SSO login, so in this mode:

* there is no local gateway, no harness SDK client and no JWT;
* the CLI profile uses the ``ai-run-sso`` provider with ``authMethod: sso``;
* the SSO credential the CLI stored for the stand (``codemie profile login --url <stand>``
  in a separate, isolated home named by ``CLI_PREVIEW_HOME``) is copied into the test-owned
  CLI home (one encrypted file, ``.codemie/credentials/sso-<hash>.enc``) and goes away with it;
* the model catalog is read with the CLI's own catalog code;
* a read-back that needs the SDK client fails with a clear ``blocked:`` precondition message.

Settings (``CredentialsManager.get_parameter``): ``CLI_STAND`` (``local`` default | ``preview``),
``CLI_PREVIEW_URL`` (origin of the preview stand; required, no default: the repository is
public), ``CLI_PREVIEW_HOME`` (the isolated home that holds the SSO login; no default).
"""

import hashlib
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import pytest

from codemie_test_harness.tests.utils.credentials_manager import CredentialsManager

STAND_PREVIEW = "preview"

BLOCKED_NO_PREVIEW_URL = "blocked: CLI_PREVIEW_URL is not set (origin of the preview stand; CLI_STAND=preview needs it)"
BLOCKED_NO_CLIENT = (
    "blocked: no harness client on this stand (CLI_STAND=preview): the harness client cannot "
    "sign in to the preview stand (browser SSO only), so the backend read-back this test needs "
    "(conversations / CLI analytics through the SDK client) is not available"
)


def is_preview_stand() -> bool:
    """True when ``CLI_STAND=preview`` selects the deployed preview stand."""
    return (
        CredentialsManager.get_parameter("CLI_STAND", "local") or "local"
    ).strip().lower() == STAND_PREVIEW


def preview_url() -> str:
    """Origin of the preview stand, without a trailing slash."""
    url = CredentialsManager.get_parameter("CLI_PREVIEW_URL", "")
    if not url:
        pytest.fail(BLOCKED_NO_PREVIEW_URL, pytrace=False)
    return url.rstrip("/")


class PreviewStand:
    """Stand-in for ``LocalGateway`` on the preview stand: only ``base_url`` is real."""

    @property
    def base_url(self) -> str:
        return preview_url()


class NoHarnessClient:
    """The ``cli_client`` of the preview stand: every use fails as a blocked precondition."""

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        pytest.fail(BLOCKED_NO_CLIENT, pytrace=False)


def jwt_token_args(token: str) -> list:
    """``--jwt-token <token>`` for a non-empty token, nothing for the preview stand's empty one."""
    return ["--jwt-token", str(token)] if str(token) else []


TUI_JWT_ENV = "CLI_TUI_JWT"
TUI_JWT_PLACEHOLDER = "{{CLI_TUI_JWT}}"


def tui_jwt_args(token: str) -> list:
    """``--jwt-token`` with a placeholder for ``tui_pty_session.mjs`` (the token never goes to disk)."""
    return ["--jwt-token", TUI_JWT_PLACEHOLDER] if str(token) else []


def tui_env(env: dict, token: str) -> dict:
    """``env`` plus the token for the pseudo-terminal helper, which substitutes the placeholder."""
    return dict(env, **({TUI_JWT_ENV: str(token)} if str(token) else {}))


def _credential_file_name(url: str) -> str:
    """File name the CLI's credential store gives the SSO credential of ``url`` (protocol+host)."""
    return f"sso-{hashlib.sha256(url.lower().rstrip('/').encode()).hexdigest()}.enc"


def copy_sso_credential(home_path: Path) -> Optional[str]:
    """Copy the preview SSO credential into the test-owned home; an error text, or None on success."""
    source_home = CredentialsManager.get_parameter("CLI_PREVIEW_HOME", "")
    if not source_home:
        return (
            "blocked: CLI_PREVIEW_HOME is not set (the isolated home that holds the SSO login "
            "made with `codemie profile login --url <preview stand>`)"
        )
    name = _credential_file_name(preview_url())
    source = Path(source_home) / ".codemie" / "credentials" / name
    if not source.is_file():
        return (
            f"blocked: no SSO credential for {preview_url()} under CLI_PREVIEW_HOME "
            "(sign in again with `codemie profile login --url <preview stand>` in that home)"
        )
    target_dir = home_path / ".codemie" / "credentials"
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target_dir / name)
    return None


def read_preview_catalog(home, helper: Path, code_dir: Path) -> list:
    """Catalog entries (``deployment_name`` / ``base_name``) read by the CLI's own catalog code."""
    from codemie_test_harness.tests.utils.cli_agent_utils import run_process

    error = copy_sso_credential(home.path)
    if error:
        pytest.fail(error, pytrace=False)
    result = run_process(
        ["node", helper, code_dir, preview_url()],
        env=home.env,
        cwd=home.path,
        timeout=90,
    )
    if result.returncode != 0:
        pytest.fail(
            f"blocked: the CLI could not read the model catalog of {preview_url()} "
            f"(SSO expired?): {result.describe()}",
            pytrace=False,
        )
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    return [SimpleNamespace(**entry) for entry in json.loads(lines[-1])]
