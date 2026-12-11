// Drive an interactive CLI under a pseudo-terminal (winpty backend on Windows, where the ConPTY
// backend does not start without a real console) and print one JSON object on the last line.
//
// usage: node tui_pty_session.mjs <codemie-code dir> <spec json file>
// spec:  { file, args, cwd, startupWaitMs, prompt (null = type nothing), readyPattern (optional:
//          input placeholder to wait for before typing), readyTimeoutMs, answerPattern,
//          answerTimeoutMs, quitKeys: [ ... ], quitTimeoutMs }
// The token never goes into the spec file: an argument equal to {{CLI_TUI_JWT}} is replaced with the
// CLI_TUI_JWT environment variable, which the spawned CLI does not inherit.
// result: { aliveAfterStartup, answerSeen, exited, exitCode, screen }
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const [codeDir, specFile] = process.argv.slice(2);
const spec = JSON.parse(readFileSync(specFile, 'utf8'));
const pty = createRequire(join(codeDir, 'package.json'))('node-pty');
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const ANSI = /\u001b\[[0-9;?]*[ -/]*[@-~]|\u001b\][^\u0007]*\u0007/g;

const jwt = process.env.CLI_TUI_JWT ?? '';
const childEnv = { ...process.env };
delete childEnv.CLI_TUI_JWT;
const args = spec.args.map((arg) => (arg === '{{CLI_TUI_JWT}}' ? jwt : arg));

const term = pty.spawn(spec.file, args, {
  name: 'xterm-256color',
  cols: 160,
  rows: 50,
  cwd: spec.cwd,
  env: childEnv,
  useConpty: false,
});
let raw = '';
let exited = false;
let exitCode = null;
term.onData((chunk) => {
  raw += chunk;
});
term.onExit((event) => {
  exited = true;
  exitCode = event.exitCode;
});
// The token is scrubbed from the whole screen text before any caller slices it.
const scrub = (text) => (jwt ? text.split(jwt).join('<JWT>') : text);
const screen = () => scrub(raw.replace(ANSI, '').replace(/\r/g, ''));

await sleep(spec.startupWaitMs);
const aliveAfterStartup = !exited;
let answerSeen = false;
let answerAfterMs = null;
let readySeen = null;
let typeAttempts = 0;
let promptEchoed = null;
const escapeRegExp = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
if (aliveAfterStartup && spec.prompt != null) {
  // A fixed startup wait is not a readiness signal: the TUI can draw its input box before it
  // reads keys, and keys typed in that window are dropped (an empty input box, no turn started).
  // Wait for the input placeholder, type, and read the typed text back from the screen before
  // pressing enter; type again (after clearing the line) when it did not arrive.
  if (spec.readyPattern) {
    const ready = new RegExp(spec.readyPattern, 'm');
    const readyDeadline = Date.now() + (spec.readyTimeoutMs ?? 30000);
    while (!exited && !ready.test(screen()) && Date.now() < readyDeadline) await sleep(250);
    readySeen = ready.test(screen());
    await sleep(1500); // let the TUI finish its first render and attach the key reader
  }
  const echo = new RegExp(escapeRegExp(spec.prompt));
  promptEchoed = false;
  for (let attempt = 1; attempt <= 4 && !exited && !promptEchoed; attempt++) {
    typeAttempts = attempt;
    const mark = screen().length;
    term.write(spec.prompt);
    const echoDeadline = Date.now() + 4000;
    while (!exited && Date.now() < echoDeadline) {
      if (echo.test(screen().slice(mark))) {
        promptEchoed = true;
        break;
      }
      await sleep(250);
    }
    if (!promptEchoed) {
      term.write('\u0015'); // ctrl+u: clear whatever part of the line arrived
      await sleep(1500);
    }
  }
  await sleep(500);
  term.write('\r');
  const started = Date.now();
  const pattern = new RegExp(spec.answerPattern, 'm');
  while (!exited && Date.now() - started < spec.answerTimeoutMs) {
    if (pattern.test(screen())) {
      answerSeen = true;
      answerAfterMs = Date.now() - started;
      break;
    }
    await sleep(500);
  }
}
const screenAtAnswer = screen();
if (!exited) {
  for (const keys of spec.quitKeys) {
    term.write(keys);
    await sleep(1500);
    if (exited) break;
  }
  const waited = Date.now();
  while (!exited && Date.now() - waited < spec.quitTimeoutMs) await sleep(250);
}
if (!exited) {
  try {
    term.kill();
  } catch {}
}
console.log(
  JSON.stringify({
    aliveAfterStartup,
    answerSeen,
    answerAfterMs,
    readySeen,
    typeAttempts,
    promptEchoed,
    exited,
    exitCode,
    screenAtAnswer: screenAtAnswer.slice(-6000),
    screenEnd: screen().slice(-1500),
  }),
);
process.exit(0);
