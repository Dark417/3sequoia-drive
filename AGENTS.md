# 3sequoia-drive - Agent Rules

> Rules every AI agent follows in this project. Humans: see `README.md`.

## Index

- [1. Project](#1-project)
- [2. Core Rules](#2-core-rules)
- [3. What Loads When](#3-what-loads-when)
- [4. Commands](#4-commands)
- [5. Housekeeping](#5-housekeeping)
- [6. Memory, History, Context](#6-memory-history-context)
- [7. Skills](#7-skills)

---

## 1. Project

- **What**: TODO, one line.
- **Stack**: TODO (language, framework, datastore).
- **Layout**: see `README.md` section 2; update it when the layout changes.

## 2. Core Rules

These apply to every task. The detail is in `.agents/rules/ai-coding.md`.

- **Think before coding**: state assumptions; if the request has two readings, ask.
- **Simplicity first**: the least code that solves it; nothing unrequested.
- **Surgical changes**: every changed line traces to the request; no drive-by cleanup.
- **Goal-driven**: define a check that can pass or fail, and run it before saying done.
- **Stop and ask** before any of these:
  - deleting files, force-pushing, dropping data;
  - adding a dependency;
  - touching anything outside this folder;
  - handling secrets or credentials;
  - an ambiguity that changes the design.

## 3. What Loads When

| File | Loaded | How |
|---|---|---|
| `AGENTS.md` | always | every tool |
| `.agents/rules/*.md` | always | Claude Code imports them, Antigravity auto-loads them |
| `.agents/history.md` | on demand | read the top 3 entries when resuming work |
| `docs/index.md`, `docs/*` | on demand | read the index, then only the docs the task touches |
| `.agents/skills/*` | on task | name and description always; body when the task matches |

- Tools that do not load `.agents/rules/*.md` themselves (Codex, Gemini CLI, Cline) must read those files by name.
  - Skip any file whose content is already in your context.

## 4. Commands

| Task | Command |
|---|---|
| Install | TODO |
| Run | TODO |
| Test | TODO |

## 5. Housekeeping

- Stay inside this project folder unless asked.
- Never commit secrets: `.env`, keys, tokens. Keep a `.env.example` instead.
- Changing the stack, commands or layout updates `README.md` and this file in the same change.
- Adding or removing a file in `.agents/rules/` updates the `CLAUDE.md` imports in the same change.
- Explicit task instructions beat this file; this file beats user-level rules.

## 6. Memory, History, Context

- **Memory** (`.agents/rules/memory.md`): one line per durable fact about this project.
  - Examples: a decision and why, a gotcha, a command that works.
  - Keep it under about 50 lines; prune lines that went stale.
  - Facts about the user belong at user level, not here.
- **History** (`.agents/history.md`): after a work session, add an entry at the top.
  - Entry: date, what changed, what is next.
- **Context** (`docs/`): specs, designs, API notes, decisions.
  - Add every new doc to `docs/index.md` with a "read when" line.
- All three are committed: no secrets, no personal data.

## 7. Skills

- Project skills live in `.agents/skills/<name>/SKILL.md`, shared by every tool.
- User-level skills (for example `coding-workflow`) still apply when installed.
- Never give a project skill the same name as a user-level skill; tools resolve duplicates differently.