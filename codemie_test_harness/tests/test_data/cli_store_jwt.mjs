// Stores the JWT the CodeMie CLI needs for its analytics upload, using the CLI's own credential store.
// Usage: node cli_store_jwt.mjs <path to the codemie-code repo (built dist/)> <gateway origin>
// The token is read only from the LOCAL_TEST_JWT environment variable of this process and is never printed.
// The credential lands in the HOME / USERPROFILE of the calling process (the test-owned CLI home).
import { pathToFileURL } from 'node:url';

const root = process.argv[2];
const origin = process.argv[3];
const jwt = process.env.LOCAL_TEST_JWT;
if (!root || !origin || !jwt) {
  console.error('usage: LOCAL_TEST_JWT=<token> node cli_store_jwt.mjs <codemie-code dir> <gateway origin>');
  process.exit(2);
}
const { storeSSOAuth } = await import(
  pathToFileURL(root + '/dist/providers/plugins/sso/auth/resolver.js').href
);
const stored = await storeSSOAuth({ success: true, apiUrl: origin + '/code-assistant-api', jwt }, origin);
console.log(stored ? 'stored ' + stored.type : 'NOT stored');
process.exit(stored ? 0 : 1);
