---
name: "update-base-project"
description: "Use only when I say 'update base' or 'update base project' inside a working project: find the workflow rules written in this project that are project-agnostic (branching, branch names, push rules, hand-over, report format) and copy them into the matching part of the base template D:\\1X\\2c-0base."
---

# update-base-project

> Carry general workflow rules from the project I am working in back to the base template, so the next project starts with them.
> Source of truth: `D:\1X\2c-0base\.agents\skills\update-base-project\`. The user-level copy in `~/.claude/skills/` follows it (skill `skill-update-base-to-user`).

## Index

- [1. Trigger](#1-trigger)
- [2. Direction](#2-direction)
- [3. What Counts As General](#3-what-counts-as-general)
- [4. Steps](#4-steps)
- [5. Where Each Thing Goes](#5-where-each-thing-goes)
- [6. Report](#6-report)
- [7. Don't](#7-dont)

---

## 1. Trigger

On demand only; never run it on your own.

- I say `update base` or `update base project` while working in a project.
- The project is the current working project; the base is `D:\1X\2c-0base`.
- If the current folder is the base itself, or was not made from it, say so and stop.

## 2. Direction

Rules flow one way: project to base.

- The project was copied from the base, then grew its own rules.
- Copy the general ones back to the base.
- Leave the project as it is: it already has the rule, and its extra content stays.
- Never copy base content into the project here; that is skill `project-init-update`, update mode.
- Precedence, for reference: explicit task instructions beat project rules; project rules beat user-level rules.

## 3. What Counts As General

A rule is general when it describes how work flows, not what this project is.

- **Test**: would the sentence still be true in a project with another stack and another domain?
- **Yes, copy** (after removing project names):
  - Branching strategy, branch names, who may push what, pull-request flow.
  - Session start and hand-over steps, progress or history file conventions.
  - Commit message format, report format, when to stop and ask.
  - How agents, hooks or roles are arranged, when stated without project detail.
  - Doc conventions: where docs live, how the index is kept.
- **No, skip**:
  - Stack, commands, layout, file paths below the template's own files.
  - Domain facts, decisions, phases, task lists, known issues, dated history.
  - Anything already in the base in other words.
- **Unsure**: ask me, in one batch, with the exact line and where it would go.

## 4. Steps

1. Read the base: `AGENTS.md`, `CLAUDE.md`, `README.md`, `.gitignore`, `.agents/rules/*`, `.agents/skills/*`, `docs/index.md`.
2. Read the same files in the project, plus any rule file the project added under `.agents/rules/`.
3. List what the project has that the base lacks, one line each, with its source file and section.
   - In a git project, `git log` on those files shows what was added since the copy.
4. Sort each line with section 3: copy, skip, or ask.
5. Rewrite each line to copy so it stands in any project.
   - Replace project names with `{{PROJECT_NAME}}`; replace project values with `TODO` or a neutral example.
   - Keep it as short as the base's own lines: always-loaded files cost tokens on every turn.
6. Write it into the matching section of the matching base file (section 5); edit in place, keep the base's shape and numbering.
   - A new section only when no section fits; then add it to that file's Index.
   - A new file in `.agents/rules/` also gets its `@` line in the base `CLAUDE.md`.
7. Keep the template working: `{{PROJECT_NAME}}`, `{{DATE}}` and the `base-only` markers in `README.md` stay intact.
8. If a skill under the base's `.agents/skills/` changed, run skill `skill-update-base-to-user`.

## 5. Where Each Thing Goes

| In the project | In the base |
|---|---|
| A rule in `AGENTS.md` | Same section of `AGENTS.md` |
| A rule file in `.agents/rules/` | Same file; a new file only if the whole file is general |
| A layout or tool note in `README.md` | Same section of `README.md` |
| An ignore pattern | `.gitignore` |
| A doc convention | `docs/index.md` or `AGENTS.md` section 6 |
| A project skill | Not copied; name it in the report and I decide |

- Skills in the base are hand-picked by me, one by one. Propose; do not add.

## 6. Report

- One line per change: base file, section, the line added or changed.
- One line per skipped candidate that was close, with the reason.
- Questions for the unsure ones, through the question UI, in one batch.
- No change to the project's own files, so say "project unchanged".

## 7. Don't

- Don't remove or shorten anything in the project.
- Don't copy project-specific facts, dated entries or task lists.
- Don't copy a rule the base already states in other words.
- Don't run `project-init-update` or touch other projects made from the base.
- Don't edit user-level rules here; that is skill `update-map`.
