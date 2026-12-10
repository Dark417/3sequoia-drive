// Stop hook: Claude may not stop while the fast checks fail or tests were weakened.
// Skips when there is nothing to check (no scripts/verify.py yet, or no code change since
// the last verified commit), so plain questions are not slowed down.
import { execSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

let input = {};
try { input = JSON.parse(readFileSync(0, 'utf8') || '{}'); } catch { process.exit(0); }
if (input.stop_hook_active) process.exit(0);

const root = process.env.CLAUDE_PROJECT_DIR || input.cwd || process.cwd();
if (!existsSync(join(root, 'scripts', 'verify.py'))) process.exit(0);

const sh = (cmd) => execSync(cmd, { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], maxBuffer: 32 * 1024 * 1024 });
const block = (reason) => { process.stdout.write(JSON.stringify({ decision: 'block', reason })); process.exit(0); };

const stateDir = join(root, '.agents', 'state');
const marker = join(stateDir, '.verified');          // git-ignored: sha of the last commit that passed
const CODE = '1java 2python ui-web contracts tests scripts';

let head = '', dirty = '', base = 'HEAD';
try {
  head = sh('git rev-parse HEAD').trim();
  dirty = sh(`git status --porcelain -- ${CODE}`).trim();
} catch { process.exit(0); }
const verified = existsSync(marker) ? readFileSync(marker, 'utf8').trim() : '';
if (!dirty && verified === head) process.exit(0);
if (verified) { try { sh(`git cat-file -e ${verified}`); base = verified; } catch { base = 'HEAD'; } }

// 1. Tests must not be weakened.
let diff = '';
try { diff = sh(`git diff ${base} -- tests 1java 2python ui-web`); } catch { diff = ''; }
const weakened = diff.split('\n').filter((l) =>
  /^\+(?!\+\+).*(\b(describe|it|test)\.(skip|only|fixme)\(|@pytest\.mark\.(skip|skipif|xfail)|pytest\.skip\(|@Disabled)/.test(l));
if (weakened.length) {
  block(`Tests were weakened (skip / only / xfail / @Disabled added):\n${weakened.slice(0, 5).join('\n')}\nRemove them and fix the cause instead.`);
}
if (!existsSync(join(stateDir, 'ACCEPTANCE_UNLOCKED'))) {
  let acc = '';
  try { acc = sh(`git diff --name-only ${base} -- tests/acceptance`).trim(); } catch { acc = ''; }
  let accNew = '';
  try { accNew = sh('git status --porcelain -- tests/acceptance').trim(); } catch { accNew = ''; }
  if (acc || accNew) {
    block(`tests/acceptance is locked for implementers, but these changed:\n${acc || accNew}\nRevert them (git restore). Only the planner changes acceptance tests.`);
  }
}

// 2. Fast checks must pass.
try {
  sh('python scripts/verify.py logic');
} catch (e) {
  const out = `${e.stdout || ''}\n${e.stderr || ''}`.trim().split('\n').slice(-40).join('\n');
  block(`python scripts/verify.py logic failed. Fix the cause; do not edit tests to make it pass.\n${out}`);
}

if (!dirty) { try { mkdirSync(stateDir, { recursive: true }); writeFileSync(marker, head + '\n'); } catch { /* best effort */ } }
process.exit(0);
