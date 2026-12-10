# Setup

> Claude Code configuration prepared for this project, not active yet. A remote session may not write into `.claude/`, so you install it yourself.

## Install

1. Read `setup/claude/settings.json` and the three scripts in `setup/claude/hooks/`. They run on your machine.
2. Double-click `setup/install-claude-config.cmd`. It copies `setup/claude/*` into `.claude/`.
3. Open Claude Code in this folder and run `/status`: "Project settings" should be listed.

## What gets installed

| File | What it does |
|---|---|
| `settings.json` | Allow list (tests, tools, local git), deny list (push, hard reset, clean, `.env*`), hook wiring |
| `hooks/guard-shell.mjs` | Blocks push to `main`, force-push, `reset --hard`, `clean`, recursive force delete, `terraform apply` / `destroy` and `.env` access in any shell command |
| `hooks/verify-on-stop.mjs` | Claude may not stop while `python scripts/verify.py logic` fails, tests gained a skip marker, or `tests/acceptance` changed |
| `hooks/log-request.mjs` | Appends each prompt and each stop to `.chat-log/requests.jsonl` (git-ignored) |
| `agents/implementer.md` | One task at a time; done is decided by `python scripts/verify.py` |
| `agents/playtester.md` | Uses the app like a hostile customer, writes `reports/playtest/<run>/Report.md`; never edits source |
| `agents/evaluator.md` | Read-only phase review |

- After installing, `setup/claude/` stays as the reviewed source. Change it there, then install again.
- Copied from `g-rainierdrive` and adapted (2026-12-10). Tested here: `guard-shell.mjs` with simulated input. Not tested: `verify-on-stop.mjs` against a failing run, the settings file and agents inside a real Claude Code session, and `scripts/autorun.ps1`.
