// Drives the codemie-pi product code that has no command line of its own, in the calling process's
// HOME / USERPROFILE (the test-owned CLI home). It loads the built dist of the codemie-code repo.
// Usage: node cli_pi_probe.mjs <codemie-code dir> <action> <project dir> [catalog json file]
//   packages  install the required Pi packages (the step `codemie install pi` runs for an already
//             installed Pi) into the home's Pi agent dir, then copy that dir into the project's
//             managed agent dir the way a launch does. It does NOT install the Pi agent or the CLI.
//   mcp       print the MCP server summary the CLI reports for codemie-pi in the project (JSON)
//   models    build the managed agent dir's models.json from a stub catalog served from the given
//             JSON file (a list of catalog model entries)
import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const [root, action, project, catalogFile] = process.argv.slice(2);
if (!root || !action || !project) {
  console.error('usage: node cli_pi_probe.mjs <codemie-code dir> <packages|mcp|models> <project dir> [catalog json]');
  process.exit(2);
}
const load = (relative) => import(pathToFileURL(`${root}/dist/${relative}`).href);

if (action === 'packages') {
  const { installRequiredPiPackages } = await load('agents/plugins/pi/pi.packages.js');
  const { preparePiAgentDir } = await load('agents/plugins/pi/pi.setup.js');
  await installRequiredPiPackages({ cliCommand: 'pi', cwd: project });
  await preparePiAgentDir(project);
} else if (action === 'mcp') {
  const { PiPluginMetadata } = await load('agents/plugins/pi/pi.plugin.js');
  const { getMCPConfigSummary } = await load('utils/mcp-config.js');
  console.log(JSON.stringify(await getMCPConfigSummary(PiPluginMetadata.mcpConfig, project)));
} else if (action === 'models') {
  const { fetchAndBuildPiModels } = await load('agents/plugins/pi/pi.models.js');
  const catalog = readFileSync(catalogFile, 'utf-8');
  const server = createServer((_request, response) => {
    response.writeHead(200, { 'content-type': 'application/json' });
    response.end(catalog);
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    await fetchAndBuildPiModels(
      {
        CODEMIE_BASE_URL: `http://127.0.0.1:${server.address().port}`,
        CODEMIE_JWT_TOKEN: 'stub-token-not-a-secret',
        CODEMIE_API_KEY: 'stub-key',
      },
      project,
    );
  } finally {
    server.close();
  }
} else {
  console.error(`unknown action ${action}`);
  process.exit(2);
}
process.exit(0);
