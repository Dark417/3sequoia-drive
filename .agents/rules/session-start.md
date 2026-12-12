# Session Start

> Always loaded, in every tool. It does in words what the Claude Code SessionStart hook does by itself.

- First action of every new conversation, before reading or editing anything: run `sh scripts/session-start.sh` and follow its ACTION lines (switch to the work branch, review first, or branch from `main`). Do it even when the user's first message is only "continue".
- "continue" (or 继续) means: resume the next task from the top entry of `.agents/state/PROGRESS.md` on the work branch the script names, following `AGENTS.md`.
- "handoff" (or 交接, or "hand off to <tool>") means: stop at a safe point, then
  1. run the current task's check if it finishes within a few minutes;
  2. add a new top Progress entry: what is done, what is not, the check result (or "not run"), the exact next step;
  3. add a history entry and a chat-log entry;
  4. commit everything on the work branch (message `WIP <task id>: ...` when the task is unfinished) and push;
  5. finish with `git status` clean and the branch equal to `origin`; reply with the branch and the commit.
  The next session, on any tool or device, then only needs "continue".
- Never trust the branch the editor opened; the script decides. Running it twice (hook and by hand) is harmless.
