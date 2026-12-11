# Session Start

> Always loaded, in every tool. It does in words what the Claude Code SessionStart hook does by itself.

- First action of every new conversation, before reading or editing anything: run `sh scripts/session-start.sh` and follow its ACTION lines (switch to the work branch, review first, or branch from `main`). Do it even when the user's first message is only "continue".
- "continue" (or 继续) means: resume the next task from the top entry of `.agents/state/PROGRESS.md` on the work branch the script names, following `AGENTS.md`.
- Never trust the branch the editor opened; the script decides. Running it twice (hook and by hand) is harmless.
