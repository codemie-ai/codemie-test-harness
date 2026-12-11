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

"""codemie-pi without pi-mcp-adapter: required packages, MCP server counting, model context window.

Pi's package install, MCP summary and ``models.json`` builder have no command line of their own,
so ``cli_pi_probe.mjs`` calls the built product functions inside the test-owned home.
"""

import json

import pytest
from hamcrest import (
    all_of,
    assert_that,
    contains_exactly,
    contains_inanyorder,
    contains_string,
    equal_to,
    has_item,
    is_not,
    not_,
)

from codemie_test_harness.tests.test_data.cli_agent_test_data import (
    PI_AGENT_DIR_MCP_SERVERS,
    PI_CATALOG_SIZED_MODEL,
    PI_CATALOG_SIZED_WINDOW,
    PI_CATALOG_UNSIZED_MODEL,
    PI_MALFORMED_MCP_FILE,
    PI_MCP_ADAPTER_PACKAGE,
    PI_NAME_GUESS_WINDOW,
    PI_PROBE_HELPER,
    PI_PROJECT_MCP_SERVERS,
    PI_REQUIRED_PACKAGES,
    pi_catalog_entries,
)
from codemie_test_harness.tests.utils.cli_agent_session_utils import (
    mcp_summary,
    write_mcp_file,
)
from codemie_test_harness.tests.utils.cli_agent_utils import (
    pi_list,
    pi_managed_agent_dir,
    read_text_files,
    run_pi_probe,
)

# One xdist group: the CLI specs share the local gateway port, the session CLI home and the
# preview SSO credential. They need a built codemie-code checkout, so a gated default run skips them.
pytestmark = [
    pytest.mark.xdist_group("cli_agents"),
    pytest.mark.requires_setting("CODEMIE_CODE_DIR"),
]


# @case cli_agents_TC_004
# cli_agents_TC_004 coverage: 1-3
# note: steps 1-2 call the product's own functions through cli_pi_probe.mjs, because `codemie-pi setup`
# has no package-install form; the asserted superpowers package id (git:github.com/obra/superpowers)
# differs from the case's `npm:superpowers` (the id the product installs)
@pytest.mark.cli_agents
@pytest.mark.api
def test_pi_package_install_skips_mcp_adapter(pi_scratch, cli_code_dir):
    """Steps:
    1. Install the required Pi packages in the scratch project (exit 0). The package step has no
       `codemie-pi setup` form: `setup` only has `assistants` and `skills`; the install lives in
       `codemie install pi`, which also reinstalls the CLI globally, so the helper runs the
       same product function inside the test-owned home.
    2. `pi list` on the managed agent dir lists `npm:pi-subagents` and the superpowers package
       (`git:github.com/obra/superpowers`) and not `pi-mcp-adapter`.
    3. The install output, the CLI log and Pi's settings never name `pi-mcp-adapter`.
    """
    scratch = pi_scratch
    managed_dir = pi_managed_agent_dir(scratch.project)
    # The precondition lists with a throw-away agent dir: `pi list` creates the dir it is pointed
    # at, and a pre-existing managed dir would change what the install step does there.
    before = pi_list(
        scratch.home, scratch.project, scratch.project.parent / "pre-agent"
    )
    assert_that(before.returncode, equal_to(0), before.describe())
    assert_that(
        before.stdout,
        all_of(*[not_(contains_string(package)) for package in PI_REQUIRED_PACKAGES]),
        "precondition: pi list starts empty",
    )
    assert_that(
        before.output,
        not_(contains_string(PI_MCP_ADAPTER_PACKAGE)),
        "precondition: pi list starts without pi-mcp-adapter",
    )
    install = run_pi_probe(
        scratch.home, PI_PROBE_HELPER, cli_code_dir, "packages", scratch.project
    )
    assert_that(install.returncode, equal_to(0), install.describe())

    listed = pi_list(scratch.home, scratch.project, managed_dir)
    assert_that(listed.returncode, equal_to(0), listed.describe())
    assert_that(
        listed.stdout,
        all_of(*[contains_string(package) for package in PI_REQUIRED_PACKAGES]),
        listed.describe(),
    )
    assert_that(listed.output, not_(contains_string(PI_MCP_ADAPTER_PACKAGE)))

    cli_log = read_text_files(scratch.home.logs_dir, "*.log")
    assert_that(
        cli_log,
        all_of(
            *[
                contains_string(f"Installed package: {package}")
                for package in PI_REQUIRED_PACKAGES
            ]
        ),
    )
    settings = (scratch.home.path / ".pi" / "agent" / "settings.json").read_text(
        encoding="utf-8"
    )
    assert_that(install.output, not_(contains_string(PI_MCP_ADAPTER_PACKAGE)))
    assert_that(cli_log, not_(contains_string(PI_MCP_ADAPTER_PACKAGE)))
    assert_that(settings, not_(contains_string(PI_MCP_ADAPTER_PACKAGE)))


# @case cli_agents_TC_004
# cli_agents_TC_004 coverage: 4-6
@pytest.mark.cli_agents
@pytest.mark.api
def test_pi_counts_mcp_servers_from_project_and_agent_dir_files(
    pi_scratch, cli_code_dir
):
    """Steps:
    4. With `.pi/mcp.json` (proj-a) and the managed agent dir `mcp.json` (agent-a, agent-b), the
       CLI's MCP summary counts 3 servers: 1 from the project file, 2 from the agent dir.
    5. With `.pi/mcp.json` malformed, the project file counts 0, the 2 agent-dir servers still
       count; exit 0 and no stack trace.
    6. With both files deleted, the summary counts 0; exit 0 and no stack trace.
    The summary is the one the CLI sends with its analytics (no command prints it), read through
    the built `getMCPConfigSummary` with the Pi plugin's own MCP source definition.
    """
    project_file = pi_scratch.project / ".pi" / "mcp.json"
    agent_file = pi_managed_agent_dir(pi_scratch.project) / "mcp.json"
    write_mcp_file(project_file, PI_PROJECT_MCP_SERVERS)
    write_mcp_file(agent_file, PI_AGENT_DIR_MCP_SERVERS)

    both, _ = mcp_summary(pi_scratch, cli_code_dir)
    assert_that(both["totalServers"], equal_to(3), f"summary: {both}")
    assert_that(both["localServerNames"], contains_exactly("proj-a"))
    assert_that(both["userServerNames"], contains_exactly("agent-a", "agent-b"))
    assert_that(
        both["serverNames"], contains_inanyorder("proj-a", "agent-a", "agent-b")
    )

    write_mcp_file(project_file, raw=PI_MALFORMED_MCP_FILE)
    malformed, _ = mcp_summary(pi_scratch, cli_code_dir)
    assert_that(malformed["localServers"], equal_to(0), f"summary: {malformed}")
    assert_that(malformed["userServers"], equal_to(2), f"summary: {malformed}")
    assert_that(malformed["totalServers"], equal_to(2), f"summary: {malformed}")
    assert_that(malformed["userServerNames"], contains_exactly("agent-a", "agent-b"))

    project_file.unlink()
    agent_file.unlink()
    none, _ = mcp_summary(pi_scratch, cli_code_dir)
    assert_that(none["totalServers"], equal_to(0), f"summary: {none}")
    assert_that(none["serverNames"], equal_to([]))


# @case cli_agents_TC_004
# cli_agents_TC_004 coverage: 7-9
@pytest.mark.cli_agents
@pytest.mark.api
def test_pi_models_json_takes_context_window_from_catalog(
    pi_scratch, cli_code_dir, tmp_path
):
    """Steps:
    7. Build the managed agent dir's `models.json` from a catalog of two entries: it exists and
       parses as JSON.
    8. `claude-test-catalog` (catalog max_input_tokens 123456) has contextWindow 123456, not the
       200000 name guess.
    9. `claude-test-nosize` (no max_input_tokens) falls back to the 200000 name guess.
    The catalog is a stub the helper serves for the builder's own catalog request.
    """
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps(pi_catalog_entries()), encoding="utf-8")
    built = run_pi_probe(
        pi_scratch.home,
        PI_PROBE_HELPER,
        cli_code_dir,
        "models",
        pi_scratch.project,
        catalog=catalog,
    )
    assert_that(built.returncode, equal_to(0), built.describe())

    models_file = pi_managed_agent_dir(pi_scratch.project) / "models.json"
    assert_that(models_file.is_file(), equal_to(True), "models.json was not written")
    models = json.loads(models_file.read_text(encoding="utf-8"))
    windows = {
        entry["id"]: entry["contextWindow"]
        for provider in models["providers"].values()
        for entry in provider["models"]
    }
    assert_that(list(windows), has_item(PI_CATALOG_SIZED_MODEL), f"windows: {windows}")

    assert_that(
        windows[PI_CATALOG_SIZED_MODEL],
        equal_to(PI_CATALOG_SIZED_WINDOW),
        "catalog-sized model window",
    )
    assert_that(windows[PI_CATALOG_SIZED_MODEL], is_not(PI_NAME_GUESS_WINDOW))
    assert_that(
        windows[PI_CATALOG_UNSIZED_MODEL],
        equal_to(PI_NAME_GUESS_WINDOW),
        "unsized model window",
    )
