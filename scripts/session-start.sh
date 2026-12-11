#!/bin/sh
# Session start: where this repo stands against GitHub. Read-only apart from `git fetch`.
# Every tool runs it first (AGENTS.md section 8); Claude Code runs it from a SessionStart hook.
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)" || exit 0
echo "== session start: git state =="
git fetch --quiet --prune origin 2>/dev/null || echo "fetch FAILED: the state below is local only"
echo "branch: $(git rev-parse --abbrev-ref HEAD)"
echo "uncommitted files: $(git status --porcelain | wc -l | tr -d ' ')"
if git rev-parse --verify -q '@{u}' >/dev/null 2>&1; then
  echo "unpushed commits on this branch: $(git rev-list --count '@{u}..HEAD')"
fi
if git rev-parse --verify -q origin/main >/dev/null; then
  echo "behind origin/main: $(git rev-list --count HEAD..origin/main)  ahead: $(git rev-list --count origin/main..HEAD)"
  echo "remote branches not merged into main:"
  git branch -r --no-merged origin/main 2>/dev/null | grep -v -- '->' | sed 's/^ */  /'
fi
if command -v gh >/dev/null 2>&1; then
  echo "open pull requests:"
  gh pr list --state open --limit 10 2>/dev/null | sed 's/^/  /'
fi
if [ -f .agents/state/PROGRESS.md ]; then
  echo "== PROGRESS.md, top entry =="
  awk '/^## /{n++} n==1' .agents/state/PROGRESS.md
fi
exit 0
