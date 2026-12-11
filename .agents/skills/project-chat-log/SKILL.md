---
name: project-chat-log
description: Use in every chat that changes a coding project (code, docs, config, decisions): keep the project's chat log in .chat-log/, committed, so any tool on any device can read what was asked and done. Also when I say "save the chat".
---

# project-chat-log

> A ledger of what I asked and what the AI did, kept inside the project and committed with it.
> It feeds skill `reflect-eng`. It is not git history (what changed) and not `.agents/history.md` (one summary per session).

## 1. Where it lives

- `<project root>/.chat-log/`, committed (not git-ignored). It travels with the repo to every device and tool.
  - `requests.jsonl`: written automatically by the Claude Code hook `scripts/hooks/log-chat.sh` (one line per prompt and per stop).
  - `YYMMDD.md`: written by the agent, one file per day (my local date).
- Never put secrets, keys or tokens in it. The repo may be public: keep `Ask` to what I said about the work.
- Coding projects are listed in `D:\2Alfred\1D\2C\Projects.md` section 5.

## 2. Who writes what

| Entry point | `requests.jsonl` | `YYMMDD.md` |
|---|---|---|
| Claude Code (CLI, IDE, cloud) with `.claude/settings.json` installed | the hook, automatically | the agent: decisions and open items only |
| Any tool without the hook (a Claude chat linked to the PC, Codex, Gemini) | nothing | the agent: one entry per request |

- When I say "save the chat": write every turn of this chat that is not logged yet.
- Append only; fix a wrong entry with a new entry that says so.
- Commit the log with the work of the same turn; it is pushed with the branch.

## 3. `YYMMDD.md` format

```markdown
# Chat Log YYYY-MM-DD

## <n> · HH:MM · <3-6 word topic> · <tool> on <device>
- **Ask**: my request, close to my own words (keep my language), trimmed.
- **Did**: what the AI did, in English, including what it did not do.
- **Out**: files and commits; tests run (command, pass or fail).
- **Decisions**: what I decided (omit if none).
- **Open**: what is left hanging (omit if none).
```

- `Did` states facts. Failed and skipped steps are logged as such.
