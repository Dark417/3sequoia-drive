# Session Start

> Always loaded, in every tool. It does in words what the Claude Code SessionStart hook does by itself.

- First action of every new conversation, before reading or editing anything: run `sh scripts/session-start.sh` and follow its ACTION lines. Do it even when the user's first message is only "continue".
- "continue" (or 继续) means:
  1. run `sh scripts/session-start.sh` again, even mid-conversation and even when the model was just switched: git is the truth, not the chat;
  2. follow its ACTION lines (interrupted work first);
  3. resume the next task from the top entry of `.agents/state/PROGRESS.md` on this lane's branch, following `AGENTS.md`.
- "continue lane <branch>" picks that lane: `git switch <branch>` before step 3. A named lane beats whatever the script guessed; use it in cloud sessions when more than one lane is open.
- "handoff" (or 交接, or "hand off to <tool>") means: stop at a safe point, then
  1. run the current task's check if it finishes within a few minutes;
  2. add a new top Progress entry: what is done, what is not, the check result (or "not run"), the exact next step;
  3. add a history entry and a chat-log entry;
  4. commit everything on the lane's branch (message `WIP <task id>: ...` when the task is unfinished) and push;
  5. finish with `git status` clean and the branch equal to `origin`; reply with the branch and the commit.
  The next session, on any tool, device or model, then only needs "continue".
- Unplanned stops (usage limit, model switched in the UI, crash) give no chance to hand off. Two habits make them safe:
  - **Start mark**: before editing code for a task, commit and push a top Progress entry `Status: in progress <task id>` with the planned steps (docs-only commit).
  - **Checkpoints**: about every 20 minutes, or after each step that leaves the code building, commit `WIP <task id>: <step>` with the Progress entry's steps ticked. The post-commit hook pushes it.
  - So a cut-off session loses at most one step; the next "continue" finds the rest in git.
- Interrupted work found by the script (uncommitted changes, or a top entry still `in progress`): read `git diff` and that entry, run the task's check, then finish the task or commit it as WIP. Never discard or reset those changes.
- Never trust the branch the editor opened; the script decides. Running it twice (hook and by hand) is harmless.
