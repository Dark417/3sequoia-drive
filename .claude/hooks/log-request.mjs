// UserPromptSubmit and Stop hook: append one line per event to .chat-log/requests.jsonl.
// The log is local (git-ignored). It is the raw ledger behind the daily Markdown chat log.
import { appendFileSync, mkdirSync, readFileSync } from 'node:fs';
import { execSync } from 'node:child_process';
import { join } from 'node:path';

let input = {};
try { input = JSON.parse(readFileSync(0, 'utf8') || '{}'); } catch { process.exit(0); }
const root = process.env.CLAUDE_PROJECT_DIR || input.cwd || process.cwd();
const git = (args) => {
  try { return execSync(`git ${args}`, { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim(); }
  catch { return ''; }
};
const clip = (s, n) => (typeof s === 'string' && s.length > n ? s.slice(0, n) + '…' : s ?? '');

const line = {
  ts: new Date().toISOString(),
  event: input.hook_event_name,
  session: input.session_id,
  mode: input.permission_mode,
  branch: git('rev-parse --abbrev-ref HEAD'),
  head: git('rev-parse --short HEAD'),
};
if (input.hook_event_name === 'UserPromptSubmit') line.prompt = clip(input.prompt, 2000);
if (input.hook_event_name === 'Stop') {
  line.last = clip(input.last_assistant_message, 600);
  line.dirty = git('status --porcelain').split('\n').filter(Boolean).length;
}
try {
  mkdirSync(join(root, '.chat-log'), { recursive: true });
  appendFileSync(join(root, '.chat-log', 'requests.jsonl'), JSON.stringify(line) + '\n');
} catch { /* logging must never block the session */ }
process.exit(0);
