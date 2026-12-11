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

"""Test data for the CodeMie CLI agent specs (`tests/cli_agents`)."""

from pathlib import Path

from codemie_test_harness.tests.utils.cli_preview_utils import is_preview_stand

# CLI_STAND=preview: the preview stand's catalog names the same models differently (read from
# its catalog on 2026-12-10), so the two catalog-bound names below switch with the stand.
_PREVIEW = is_preview_stand()

PROMPT_PONG = "Reply with the single word: pong"

# The only Responses API model that answers on the local stand (preview: its catalog id).
RESPONSES_API_MODEL = (
    "gpt-5-1-codex-2025-11-13" if _PREVIEW else "gpt-5.1-codex-2025-11-13"
)
RESPONSES_API_PROVIDER_ID = "codemie-openai"
RESPONSES_API_PROVIDER_NAME = "CodeMie SSO (Responses API)"
CHAT_PROVIDER_ID = "codemie-proxy"
REPLACED_PROVIDER_ID = "openai"

# Chat-completions (low..high) model that answers on the local stand, by catalog base name.
CHAT_MODEL_BASE_NAME = "gpt-4.1-mini"
UNKNOWN_MODEL = "no-such-model-xyz"
# Two sessions of one CLI home that must be alive at the same moment (TC-001 step 6): the first
# prompt keeps a chat model busy for tens of seconds (a short answer ends before a slow process
# listing can see both engines), the retry prompt for much longer.
OVERLAP_PROMPT = (
    "Write an essay of at least ten paragraphs, eight sentences each, about the sea"
)
OVERLAP_RETRY_PROMPT = (
    "Write an essay of at least twenty paragraphs, ten sentences each, about the sea"
)
INVALID_REASONING_EFFORT = "ultra"
VALID_REASONING_EFFORTS = "minimal, low, medium, high, xhigh, max"


# Default model of the generated profiles (``gateway_profile``): a requested model that equals it
# cannot show that ``--model`` was honoured.
PROFILE_DEFAULT_MODEL = "gpt-5-2025-08-07"

PROFILE_LOCAL = "local-test"

# Node helper that stores the JWT credential the CLI needs for its analytics upload.
STORE_JWT_HELPER = Path(__file__).with_name("cli_store_jwt.mjs")

# Node helper that prints the model catalog of the preview stand (CLI_STAND=preview).
PREVIEW_CATALOG_HELPER = Path(__file__).with_name("cli_preview_catalog.mjs")

# codemie-pi: product code that has no command line of its own, driven through a Node helper.
PI_PROBE_HELPER = Path(__file__).with_name("cli_pi_probe.mjs")
PI_REQUIRED_PACKAGES = ("git:github.com/obra/superpowers", "npm:pi-subagents")
PI_MCP_ADAPTER_PACKAGE = "pi-mcp-adapter"
PI_PROJECT_MCP_SERVERS = {"proj-a": {"command": "echo", "args": ["a"]}}
PI_AGENT_DIR_MCP_SERVERS = {
    "agent-a": {"command": "echo", "args": ["b"]},
    "agent-b": {"command": "echo", "args": ["c"]},
}
PI_MALFORMED_MCP_FILE = '{"mcpServers": '
# Catalog entries: one sized by the catalog (the name guess for `claude*` would be 200000), one not.
PI_CATALOG_SIZED_MODEL = "claude-test-catalog"
PI_CATALOG_SIZED_WINDOW = 123456
PI_CATALOG_UNSIZED_MODEL = "claude-test-nosize"


def pi_catalog_entries() -> list:
    """Stub model catalog served to Pi's ``models.json`` builder: one sized and one unsized model."""
    return [
        {
            "base_name": model_id,
            "deployment_name": model_id,
            "label": model_id,
            "enabled": True,
            "multimodal": False,
            **extra,
        }
        for model_id, extra in (
            (PI_CATALOG_SIZED_MODEL, {"max_input_tokens": PI_CATALOG_SIZED_WINDOW}),
            (PI_CATALOG_UNSIZED_MODEL, {}),
        )
    ]


PI_NAME_GUESS_WINDOW = 200000

# codemie-opencode-acp (TC-009): JSON-RPC requests of the Agent Client Protocol, one per line.
ACP_INITIALIZE_ID, ACP_NEW_SESSION_ID, ACP_UNKNOWN_METHOD_ID, ACP_PROMPT_ID = 1, 2, 3, 4
ACP_INITIALIZE_PARAMS = {"protocolVersion": 1, "clientCapabilities": {}}
ACP_UNKNOWN_METHOD = "nosuch/method"
ACP_METHOD_NOT_FOUND = -32601
ACP_SESSION_ID_PATTERN = r"^ses_[A-Za-z0-9]+$"
ACP_HELP_FLAGS = (
    "--profile",
    "--model",
    "--reasoning-effort",
    "--resume",
    "--print-config",
    "OpenCode ACP mode for editor integration",
)
ACP_PRINT_CONFIG_REFUSAL = "--print-config is not supported for OpenCode ACP"
ACP_NO_CONFIG_MARKERS = ("Configuration incomplete", "Missing:")
ACP_NO_ANALYTICS_REPORT = "--no-analytics-report"

# Shared by the session fixtures of ``cli_agents/conftest.py`` and the specs that assert on them.
# OpenCode v2 session sync (``test_opencode_v2_session_sync``)
NOTES_PROMPT = "Read the file notes.txt and reply with its content only"
NOTES_FILE_CONTENT = "alpha"
STALE_V1_PROMPT = "stale v1 prompt that must not be a new conversation"
PROMPTLESS_SETTLE_SECONDS = 20
# An interactive session with a prompt: CODEMIE_DEBUG=1 floods the TUI screen, so the answer
# cannot be read from it. The helper waits this long after the prompt (the answer arrives in a few
# seconds, the process stays alive), then the quit key ends the session.
TUI_PROMPT = "Reply with the single word pong"
TUI_TURN_WINDOW_MS = 30_000
NEVER_ON_SCREEN = "(?!)"

# TUI sessions under a pseudo-terminal (sync and unverified-areas specs)
TUI_STARTUP_WAIT_MS = 10_000
TUI_ANSWER_TIMEOUT_MS = 120_000
TUI_QUIT_TIMEOUT_MS = 30_000
# OpenCode's TUI exit keys are ctrl+c / ctrl+d; ctrl+c under a Windows pseudo-terminal is
# delivered to the `.cmd` wrapper as a console signal (exit 3221225786), so ctrl+d is the quit key.
TUI_QUIT_KEYS = ["\u0004"]
# A line holding only `pong` (the TUI draws side-panel text on the same row).
TUI_ANSWER_PATTERN = r"^\s*pong(\s{2,}.*)?$"

# Areas the ticket calls not verified (``test_opencode_unverified_areas``)
REMEMBER_PROMPT = "remember the word kiwi"
RESUME_PROMPT = "What word did I ask you to remember?"
OLD_PROVIDER_ID = "openai"
COMPACTION_PROMPT = (
    "Read the whole file big.txt and reply with the number of the last line only"
)
BIG_FILE_LINES = 1500
# OpenCode starts compaction once the session tokens reach `context - reserved`; the CLI's model
# limit is 400000, so this makes a ~10k-token session compact (project `opencode.json`).
COMPACTION_RESERVED_TOKENS = 399000
EDIT_FILE = "edit-me.txt"
EDIT_PROMPT = (
    f"In {EDIT_FILE} replace the line two with two-changed and delete the line three. "
    "Reply done."
)
EDIT_ORIGINAL = b"one\ntwo\nthree\n"

# Step 6a of the Responses API model spec: the overlap of two sessions was not observed
SESSION_BLOCKED = "blocked: overlap not achieved"

# Expected values the specs assert on.
CLAMP_NOTICE = "--reasoning-effort '{asked}' not supported; using '{used}'"
SESSION_END_METRIC = "codemie_cli_session_total"
RESUMED_OLD_MODEL_REFERENCE = f"{OLD_PROVIDER_ID}/{RESPONSES_API_MODEL}"
EDIT_EXPECTED_LINES = ["one", "two-changed"]
EDIT_ADDED, EDIT_REMOVED = 1, 2

ACP_COMMAND = "codemie-opencode-acp"
STARTUP_NO_CONFIG_WAIT_SECONDS = 15
