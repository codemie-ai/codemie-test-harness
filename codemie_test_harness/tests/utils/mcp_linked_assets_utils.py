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

"""Assistants, skills and workflows that carry MCP server entries, deleted together.

Deleting a catalogue config an enabled entry still uses is refused (409), so every asset
that links a config must be gone before the config's own cleanup runs. The
``mcp_linked_assets`` fixture depends on ``catalog_mcp_config`` for exactly that order.
"""

from typing import Optional

import yaml
from codemie_sdk import CodeMieClient
from codemie_sdk.models.skill import SkillVisibility
from codemie_sdk.models.workflow import WorkflowMode

from codemie_test_harness.tests.utils.assistant_utils import AssistantUtils
from codemie_test_harness.tests.utils.logger_util import setup_logger
from codemie_test_harness.tests.utils.skill_utils import SkillsUtils
from codemie_test_harness.tests.utils.workflow_utils import WorkflowUtils
from codemie_test_harness.tests.utils.yaml_utils import (
    AssistantModel,
    StateModel,
    ToolModel,
    WorkflowYamlModel,
    prepare_yaml_content,
)

logger = setup_logger(__name__)


def mcp_workflow_yaml(
    llm_model: str,
    assistant_nodes: list[list] = (),
    tool_servers: list[dict] = (),
) -> str:
    """Sequential workflow YAML: one assistant node per ``assistant_nodes`` item (its
    mcp_servers list), then one tool node per ``tool_servers`` item (its mcp_server dict),
    chained in that order. Node ids are ``mcp_node_<n>`` and ``mcp_tool_<n>``; each node's
    state carries the same id.
    """
    assistants = [
        AssistantModel(
            id=f"mcp_node_{index}",
            model=llm_model,
            system_prompt="Node carrying MCP server entries",
            mcp_servers=list(servers),
        )
        for index, servers in enumerate(assistant_nodes)
    ]
    tools = [
        ToolModel(id=f"mcp_tool_{index}", tool="mcp_probe_tool", mcp_server=server)
        for index, server in enumerate(tool_servers)
    ]
    state_ids = [a.id for a in assistants] + [t.id for t in tools]
    states = []
    for position, state_id in enumerate(state_ids):
        following = state_ids[position + 1] if position + 1 < len(state_ids) else "end"
        is_tool = state_id.startswith("mcp_tool_")
        states.append(
            StateModel(
                id=state_id,
                assistant_id=None if is_tool else state_id,
                tool_id=state_id if is_tool else None,
                next={"state_id": following},
            )
        )
    workflow_yaml = WorkflowYamlModel(assistants=assistants, tools=tools, states=states)
    return prepare_yaml_content(workflow_yaml.model_dump(exclude_none=True))


def tool_mcp_server(entry, skip_tool_probe: bool = True) -> dict:
    """A workflow tool node's ``mcp_server`` dict from an mcp_servers entry.

    With ``skip_tool_probe`` the entry sets ``resolve_dynamic_values_in_arguments``, which
    makes save-time validation skip asking the server for its tools (the catalogue test
    server is not reachable); the catalogue checks on the entry itself still run. A tool
    whose catalogue entry is unavailable is never probed, so leave it off there.
    """
    server = entry.model_dump(exclude_none=True)
    if skip_tool_probe:
        server["resolve_dynamic_values_in_arguments"] = True
    return server


def _field(entry, name, default=None):
    return entry.get(name, default) if isinstance(entry, dict) else getattr(entry, name)


def entry_shape(entries) -> list[tuple]:
    """``(name, enabled, use_custom_config, mcp_config_id)`` of each entry, in order.

    Works on SDK ``MCPServerDetails`` and on the dicts of a parsed workflow YAML.
    """
    return [
        (
            _field(entry, "name"),
            _field(entry, "enabled", True),
            _field(entry, "use_custom_config", False),
            _field(entry, "mcp_config_id"),
        )
        for entry in entries or []
    ]


def workflow_mcp_entries(yaml_config: str) -> list[dict]:
    """Every MCP entry of a stored workflow YAML: assistant nodes first, then tool nodes."""
    parsed = yaml.safe_load(yaml_config) or {}
    entries = [
        server
        for node in parsed.get("assistants") or []
        for server in node.get("mcp_servers") or []
    ]
    entries.extend(
        node["mcp_server"]
        for node in parsed.get("tools") or []
        if node.get("mcp_server")
    )
    return entries


def unavailable_catalog_config(client: CodeMieClient, catalog_mcp_config, state: str):
    """A catalogue config made unavailable for links: ``missing`` (deleted), ``inactive``
    or ``not_public``; ``catalog_mcp_config`` is the fixture factory."""
    config = catalog_mcp_config(
        is_active=state != "inactive", is_public=state != "not_public"
    )
    if state == "missing":
        client.mcp_configs.delete(config.id)
        return config
    stored = client.mcp_configs.get(config.id)
    assert stored.is_public is (state != "not_public"), (
        f"Setup: config {config.id} is_public={stored.is_public} for state {state!r}"
    )
    assert stored.is_active is (state != "inactive"), (
        f"Setup: config {config.id} is_active={stored.is_active} for state {state!r}"
    )
    return config


class McpLinkedAssets:
    """Factory for assets carrying MCP entries; ``cleanup()`` deletes them newest first."""

    def __init__(self, client: CodeMieClient, llm_model: str):
        self._client = client
        self._llm_model = llm_model
        self._created: list[tuple[str, str, object]] = []

    @property
    def llm_model(self) -> str:
        return self._llm_model

    def assistant(
        self,
        mcp_servers: list,
        name: Optional[str] = None,
        client: Optional[CodeMieClient] = None,
        project: Optional[str] = None,
    ):
        """Create an assistant; returns the full detail (with ``mcp_servers``)."""
        utils = AssistantUtils(client or self._client)
        created = utils.create_assistant(
            llm_model_type=self._llm_model,
            mcp_servers=mcp_servers,
            assistant_name=name,
            project_name=project,
        )
        self._created.append(("assistant", created.id, utils))
        return utils.get_assistant_by_id(created.id)

    def skill(
        self,
        mcp_servers: list,
        name: Optional[str] = None,
        client: Optional[CodeMieClient] = None,
        project: Optional[str] = None,
        visibility: SkillVisibility = SkillVisibility.PROJECT,
    ):
        """Create a skill; returns the full detail (with ``mcp_servers``)."""
        utils = SkillsUtils(client or self._client)
        created = utils.create_skill(
            skill_name=name,
            mcp_servers=mcp_servers,
            project_name=project,
            visibility=visibility,
        )
        self._created.append(("skill", created.id, utils))
        return created

    def workflow(
        self,
        yaml_config: str,
        name: Optional[str] = None,
        client: Optional[CodeMieClient] = None,
        project: Optional[str] = None,
    ):
        """Create a sequential workflow from ``yaml_config``."""
        utils = WorkflowUtils(client or self._client)
        created = utils.create_workflow(
            workflow_type=WorkflowMode.SEQUENTIAL,
            workflow_yaml=yaml_config,
            workflow_name=name,
            project_name=project,
        )
        self._created.append(("workflow", created.id, utils))
        return created

    def create(
        self,
        kind: str,
        mcp_servers: list,
        name: Optional[str] = None,
        client: Optional[CodeMieClient] = None,
        project: Optional[str] = None,
    ):
        """Create one asset of ``kind`` (assistant, skill or workflow) carrying ``mcp_servers``.

        A workflow gets one assistant node holding the entries.
        """
        if kind == "assistant":
            return self.assistant(
                mcp_servers, name=name, client=client, project=project
            )
        if kind == "skill":
            return self.skill(mcp_servers, name=name, client=client, project=project)
        return self.workflow(
            mcp_workflow_yaml(self._llm_model, [mcp_servers]),
            name=name,
            client=client,
            project=project,
        )

    def stored_entries(self, kind: str, asset_id: str) -> list[tuple]:
        """The stored MCP entries of an asset, as ``entry_shape`` tuples."""
        if kind == "assistant":
            return entry_shape(self._client.assistants.get(asset_id).mcp_servers)
        if kind == "skill":
            return entry_shape(self._client.skills.get(asset_id).mcp_servers)
        return entry_shape(
            workflow_mcp_entries(self._client.workflows.get(asset_id).yaml_config)
        )

    def cleanup(self) -> None:
        for kind, asset_id, utils in reversed(self._created):
            try:
                if kind == "assistant":
                    utils.delete_assistant_by_id(asset_id)
                elif kind == "skill":
                    utils.delete_skill_by_id(asset_id)
                else:
                    utils.client.workflows.delete(asset_id)
            except Exception as e:
                logger.warning(f"Failed to delete {kind} {asset_id}: {e}")
        self._created.clear()
