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

"""codemie-opencode --reasoning-effort: variant selection and clamping per provider block."""

import pytest
from hamcrest import (
    assert_that,
    contains_string,
    ends_with,
    equal_to,
    not_,
)

from codemie_test_harness.tests.test_data.cli_agent_test_data import (
    CHAT_PROVIDER_ID,
    CLAMP_NOTICE,
    INVALID_REASONING_EFFORT,
    PROMPT_PONG,
    RESPONSES_API_MODEL,
    RESPONSES_API_PROVIDER_ID,
    VALID_REASONING_EFFORTS,
)
from codemie_test_harness.tests.utils.cli_agent_session_utils import (
    model_argument,
)

NOT_SUPPORTED = "not supported; using"
VARIANT_UNAVAILABLE = "Variant unavailable"


# One xdist group: the CLI specs share the local gateway port, the session CLI home and the
# preview SSO credential. They need a built codemie-code checkout, so a gated default run skips them.
pytestmark = [
    pytest.mark.xdist_group("cli_agents"),
    pytest.mark.requires_setting("CODEMIE_CODE_DIR"),
    # the --task runs write sessions into the shared cli_home: delete (local) or report (preview)
    pytest.mark.usefixtures("release_workdir_conversations"),
]


# @case cli_agents_TC_002
# cli_agents_TC_002 coverage: 1, 3, 4
# catches: an offered reasoning level not passed as the `#<level>` variant, clamped, or rejected
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.parametrize(
    "level",
    [
        "high",
        pytest.param(
            "minimal",
            marks=pytest.mark.xfail(
                strict=True,
                reason="known bug: offered minimal level rejected by the responses model",
            ),
        ),
    ],
)
def test_opencode_passes_offered_reasoning_level_as_variant(opencode_cli, level):
    """Steps:
    1. `--reasoning-effort high` on the Responses API model: exit 0, pong, model argument
       `codemie-openai/<model>#high`, no clamp notice in stderr.
    3. `--reasoning-effort minimal`: model argument ends `#minimal`, no clamp notice.
    4. stderr of both runs has no `Variant unavailable`.
    """
    result = opencode_cli(
        model=RESPONSES_API_MODEL, reasoning_effort=level, task=PROMPT_PONG
    )

    assert_that(result.returncode, equal_to(0), result.describe())
    assert_that(result.stdout.lower(), contains_string("pong"), result.describe())
    assert_that(
        model_argument(result),
        equal_to(f"{RESPONSES_API_PROVIDER_ID}/{RESPONSES_API_MODEL}#{level}"),
        result.describe(),
    )
    assert_that(result.stderr, not_(contains_string(NOT_SUPPORTED)), result.describe())
    assert_that(
        result.stderr, not_(contains_string(VARIANT_UNAVAILABLE)), result.describe()
    )


# @case cli_agents_TC_002
# cli_agents_TC_002 coverage: 2, 4
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.xfail(
    strict=True, reason="known bug: reasoning-max-clamped-to-level-the-model-rejects"
)
def test_opencode_clamps_max_to_xhigh_on_responses_api_model(opencode_cli):
    """Steps:
    2. `--reasoning-effort max` on the Responses API model: model argument ends `#xhigh`,
       stderr has the clamp notice, exit 0.
    4. stderr has no `Variant unavailable`.
    """
    clamped = opencode_cli(
        model=RESPONSES_API_MODEL, reasoning_effort="max", task=PROMPT_PONG
    )

    assert_that(model_argument(clamped), ends_with("#xhigh"), clamped.describe())
    assert_that(
        clamped.stderr,
        contains_string(CLAMP_NOTICE.format(asked="max", used="xhigh")),
        clamped.describe(),
    )
    assert_that(clamped.stderr, not_(contains_string(VARIANT_UNAVAILABLE)))
    assert_that(clamped.returncode, equal_to(0), clamped.describe())


# @case cli_agents_TC_002
# cli_agents_TC_002 coverage: 5
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.xfail(
    strict=True, reason="known bug: reasoning-max-not-clamped-to-high-on-chat-model"
)
def test_opencode_clamps_max_to_high_on_chat_model(opencode_cli, required_chat_model):
    """Steps:
    5. `--reasoning-effort max` on a chat-completions model: exit 0, model argument
       `codemie-proxy/<model>#high`, stderr has `not supported; using 'high'`.
    """
    clamped = opencode_cli(
        model=required_chat_model, reasoning_effort="max", task=PROMPT_PONG
    )

    assert_that(clamped.returncode, equal_to(0), clamped.describe())
    assert_that(
        model_argument(clamped),
        equal_to(f"{CHAT_PROVIDER_ID}/{required_chat_model}#high"),
    )
    assert_that(
        clamped.stderr,
        contains_string(f"{NOT_SUPPORTED} 'high'"),
        clamped.describe(),
    )


# @case cli_agents_TC_002
# cli_agents_TC_002 coverage: 6
@pytest.mark.cli_agents
@pytest.mark.api
@pytest.mark.xfail(
    strict=True, reason="known bug: reasoning-minimal-not-clamped-to-low-on-chat-model"
)
def test_opencode_clamps_minimal_to_low_on_chat_model(
    opencode_cli, required_chat_model
):
    """Steps:
    6. `--reasoning-effort minimal` on a chat-completions model: model argument ends `#low`,
       stderr has `not supported; using 'low'`.
    """
    clamped = opencode_cli(
        model=required_chat_model, reasoning_effort="minimal", task=PROMPT_PONG
    )

    assert_that(model_argument(clamped), ends_with("#low"), clamped.describe())
    assert_that(
        clamped.stderr,
        contains_string(f"{NOT_SUPPORTED} 'low'"),
        clamped.describe(),
    )


# @case cli_agents_TC_002
# cli_agents_TC_002 coverage: 7
@pytest.mark.cli_agents
@pytest.mark.api
def test_opencode_refuses_invalid_reasoning_effort(opencode_cli):
    """Steps:
    7. `--reasoning-effort ultra`: exit 1, stderr names the level and the valid values,
       no opencode process started, no pong on stdout.
    """
    refused = opencode_cli(
        model=RESPONSES_API_MODEL,
        reasoning_effort=INVALID_REASONING_EFFORT,
        task=PROMPT_PONG,
    )

    assert_that(refused.returncode, equal_to(1), refused.describe())
    assert_that(
        refused.stderr,
        contains_string(f"Invalid --reasoning-effort '{INVALID_REASONING_EFFORT}'"),
        refused.describe(),
    )
    assert_that(
        refused.stderr,
        contains_string(f"Valid values: {VALID_REASONING_EFFORTS}"),
        refused.describe(),
    )
    assert_that(
        refused.engine_launches, equal_to([]), "an opencode process was started"
    )
    assert_that(refused.stdout.lower(), not_(contains_string("pong")))
