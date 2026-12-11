// PreToolUse hook for Bash and PowerShell.
// Deny rules in settings.json match on the start of a command, so `git -C . push` or
// `cd x && git push origin main` would slip past them. This hook checks the whole command text.
import { readFileSync } from 'node:fs';

let input = {};
try { input = JSON.parse(readFileSync(0, 'utf8') || '{}'); } catch { process.exit(0); }
const cmd = String(input.tool_input?.command ?? '');

const BLOCKED = [
  [/\bgit\b[^|;&\n]*\bpush\b[^|;&\n]*(\s--force\b|\s-f\b|\s--force-with-lease\b)/i, 'force-push is not allowed'],
  [/\bgit\b[^|;&\n]*\bpush\b[^|;&\n]*\b(main|master)\b/i, 'pushing to main is not allowed; push the working branch and open a pull request'],
  [/\bterraform\b[^|;&\n]*\b(apply|destroy)\b/i, 'terraform apply / destroy needs the user; offline validate only'],
  [/\bgit\b[^|;&\n]*\breset\b[^|;&\n]*--hard\b/i, 'git reset --hard is not allowed; use git restore or git revert'],
  [/\bgit\b[^|;&\n]*\bclean\b/i, 'git clean is not allowed'],
  [/\brm\s+(-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r)\b/i, 'recursive force delete is not allowed; delete named files only'],
  [/\bRemove-Item\b[^|;\n]*-Recurse\b[^|;\n]*-Force\b|\bRemove-Item\b[^|;\n]*-Force\b[^|;\n]*-Recurse\b/i,
    'recursive force delete is not allowed; delete named files only'],
  [/(^|[\s"'\/\\=])\.env(?!\.example)(\.[\w-]+)?\b/i, 'commands must not touch .env files (they hold secrets)'],
];

for (const [re, reason] of BLOCKED) {
  if (re.test(cmd)) {
    process.stdout.write(JSON.stringify({
      hookSpecificOutput: {
        hookEventName: 'PreToolUse',
        permissionDecision: 'deny',
        permissionDecisionReason: reason,
      },
    }));
    process.exit(0);
  }
}
process.exit(0);
