# 3sequoia-drive

> TODO: one line on what this project does. Created 2026-12-02 from the `0base` template.

## Index

- [1. What This Is](#1-what-this-is)
- [2. Directory Structure](#2-directory-structure)
- [3. How AI Tools Read This Project](#3-how-ai-tools-read-this-project)
- [4. Run It](#4-run-it)

---

## 1. What This Is

- **Purpose**: TODO, two lines at most.
- **Users**: TODO.
- **Status**: new.

## 2. Directory Structure

One shared set of instruction files, so every AI tool reads the same rules, skills, memory, history and context.

```text
3sequoia-drive/
  README.md            human intro (this file)
  AGENTS.md            rules every AI agent follows; always loaded
  CLAUDE.md            pointer only: @ imports of the files below
  .gitignore
  .agents/
    rules/             always loaded
      ai-coding.md     how to work with AI on this project
      memory.md        durable facts and decisions (short)
    history.md         dated work log, newest first; on demand
    skills/            project skills: <name>/SKILL.md; on task
  docs/
    index.md           router to context docs; on demand
```

- **Always loaded**: `AGENTS.md` and `.agents/rules/`.
  - Keep them short; every line costs tokens on every turn.
- **On demand**: `.agents/history.md` and `docs/`.
  - They can grow; the agent reads them only when the task needs them.
- **CLAUDE.md** has no rules of its own.
  - Claude Code reads `CLAUDE.md`, so it imports `AGENTS.md` and the two rule files with `@`.
- There is no `.claude/` folder in git.
  - `init-proj` makes a local, git-ignored `.claude/skills` link to `.agents/skills`.
- Add code under `src/` (or your stack's convention) and list it here.

## 3. How AI Tools Read This Project

| Tool | Instructions | Rule files | Skills |
|---|---|---|---|
| Claude Code | `CLAUDE.md` | imported by `CLAUDE.md` | `.claude/skills` (link) |
| Codex | `AGENTS.md` | read by name | `.agents/skills` |
| Gemini CLI | `AGENTS.md` (needs `context.fileName`) | read by name | `.agents/skills` |
| Antigravity | `AGENTS.md` | auto-loaded from `.agents/rules/` | `.agents/skills` |
| Cline | `AGENTS.md` | read by name | `.claude/skills` (link) |

- `AGENTS.md` section 3 tells tools to read the rule files by name, skipping any already in context.
- User-level rules and skills load too.
  - Both layers are added together, not swapped; on a conflict the project wins (stated in `AGENTS.md`).
  - Skills with the same name at both levels resolve differently per tool, so never reuse a name.
- Keep the `CLAUDE.md` imports in step with the files in `.agents/rules/`.

## 4. Run It

| Task | Command |
|---|---|
| Install | TODO |
| Run | TODO |
| Test | TODO |

