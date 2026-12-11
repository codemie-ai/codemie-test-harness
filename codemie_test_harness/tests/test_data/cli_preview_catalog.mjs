// Prints the model catalog of a stand the CLI is signed in to (SSO), using the CLI's own catalog code.
// Usage: node cli_preview_catalog.mjs <path to the codemie-code repo (built dist/)> <stand origin>
// Reads the credential of the calling process's HOME / USERPROFILE (the test-owned CLI home).
// Prints one JSON line: [{"deployment_name": ..., "base_name": ...}, ...]. No credential is printed.
import { pathToFileURL } from 'node:url';

const root = process.argv[2];
const origin = process.argv[3];
if (!root || !origin) {
  console.error('usage: node cli_preview_catalog.mjs <codemie-code dir> <stand origin>');
  process.exit(2);
}
const load = (relative) => import(pathToFileURL(root + '/dist/' + relative).href);
const { resolveSSOAuth } = await load('providers/plugins/sso/auth/resolver.js');
const { authMaterial } = await load('providers/plugins/sso/auth/material.js');
const { fetchCodeMieLlmModels } = await load('providers/plugins/sso/sso.http-client.js');

const auth = await resolveSSOAuth({ provider: 'ai-run-sso', baseUrl: origin });
if (!auth) {
  console.error('no SSO credential for ' + origin);
  process.exit(1);
}
const models = await fetchCodeMieLlmModels(auth.apiUrl || origin, authMaterial(auth));
console.log(
  JSON.stringify(
    models.map((m) => ({ deployment_name: m.deployment_name ?? null, base_name: m.base_name ?? null }))
  )
);
process.exit(0);
