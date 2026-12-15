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
- **Inbox** (`.agents/state/INBOX.md`): how anyone outside the coding session (the user, a planning chat, another AI) gives the next instruction, adds tasks or answers a decision card, without a chat message. The script prints its open entries.
  - Writers: add an entry on top, `## YYYY-MM-DD HH:MM · from <who> · open`, then the instruction; commit it to the lane's branch (or to `main` through a pull request). New tasks also go into `docs/Tasks.md` and `.agents/state/tasks.json` in the same commit.
  - Coding session: do the open entries before the next task; then change `open` in the heading to `done <commit>` in the commit that finishes it. Never delete entries. An entry that asks for something only the user may decide stays open, with a decision card under it.
- **What to work on**, in this order: (1) interrupted work; (2) review findings (`needs-fixes`); (3) open inbox entries; (4) the next `todo` task in `.agents/state/tasks.json` whose dependencies pass; (5) nothing left: run the full check once, write one proposal in `docs/proposals/` for the next phase (features, acceptance checks, decision cards; no code), hand off and stop.
  - **Task board** (`docs/Task Board.md`): every task as a checkbox, Phase > Feature > Task; the one page the user reads. When a task's check passes: set `passes: true` in `tasks.json`, run `python scripts/task-board.py` (`python3` on Linux), commit both with the task. Never edit the board by hand.
  - "Done, waiting for review" is not a reason to stop while (3) or (4) has work. Never invent feature work that is in no task and no inbox entry.
