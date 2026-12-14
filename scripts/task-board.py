#!/usr/bin/env python3
"""Write docs/Task Board.md from .agents/state/tasks.json: every task as a checkbox, Phase > Feature > Task.
Run: python scripts/task-board.py  (python3 on Linux). tasks.json is the source; never edit the board by hand."""
import json, re, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
data = json.loads((root / ".agents/state/tasks.json").read_text(encoding="utf-8"))
tasks = data["tasks"] if isinstance(data, dict) else data
phases = {}
for t in tasks:
    m = re.match(r"(P\d+)(?:-(F\d+))?", t["id"])
    phases.setdefault(m.group(1), {}).setdefault(m.group(2) or "", []).append(t)
done = lambda t: bool(t.get("passes"))
box = lambda ok: "[x]" if ok else "[ ]"
def line(t, pad):
    mark = "" if done(t) else (" · blocked" if t.get("status") == "blocked" else "")
    return f"{pad}- {box(done(t))} `{t['id']}` {t['title']}{mark}"
total = len(tasks); ok = sum(map(done, tasks))
out = ["# Task Board", "",
       "> Every task, ticked when its check passes. Generated from `.agents/state/tasks.json` by `scripts/task-board.py`; do not edit by hand.",
       "> Specs: `docs/Tasks.md`. Levels: Phase > Feature > Task (older phases have no feature level).", "",
       f"**Done {ok} / {total}**", ""]
for p in sorted(phases, key=lambda x: int(x[1:])):
    all_t = [t for f in phases[p].values() for t in f]
    out.append(f"- {box(all(map(done, all_t)))} **{p}** ({sum(map(done, all_t))}/{len(all_t)})")
    for f, ts in phases[p].items():
        if f:
            out.append(f"  - {box(all(map(done, ts)))} **{p}-{f}** ({sum(map(done, ts))}/{len(ts)})")
            out += [line(t, "    ") for t in ts]
        else:
            out += [line(t, "  ") for t in ts]
(root / "docs/Task Board.md").write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"docs/Task Board.md: {ok}/{total} done")
