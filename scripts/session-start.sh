#!/bin/sh
# Session start: where this repo stands against GitHub, and which branch to work on.
# Read-only apart from `git fetch`. Every tool runs it first (AGENTS.md, Branches and Sessions);
# Claude Code runs it from a SessionStart hook.
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)" || exit 0
P=.agents/state/PROGRESS.md
top() { awk '/^## /{n++} n==1'; }
echo "== session start: git state =="
# Install the repo's git hooks for every tool (pre-commit: Progress entry; post-commit: push).
if [ -d .githooks ] && [ "$(git config core.hooksPath)" != ".githooks" ]; then
  git config core.hooksPath .githooks && echo "installed git hooks from .githooks (core.hooksPath)"
fi
git fetch --quiet --prune origin 2>/dev/null || echo "fetch FAILED: the state below is local only"
here=$(git rev-parse --abbrev-ref HEAD)
echo "you are on: $here  (uncommitted files: $(git status --porcelain | wc -l | tr -d ' '))"
if git rev-parse --verify -q '@{u}' >/dev/null 2>&1; then
  echo "unpushed commits on this branch: $(git rev-list --count '@{u}..HEAD')"
fi

# The work branch: the one open pull request into main (gh), else the newest remote branch not merged into main.
work=""; pr=""; label=""
if command -v gh >/dev/null 2>&1; then
  line=$(gh pr list --state open --base main --limit 20 \
    --json number,headRefName,isDraft,labels,updatedAt \
    --jq 'sort_by(.updatedAt) | reverse | .[] | "\(.headRefName) #\(.number) \(if .isDraft then "draft" else "open" end) \([.labels[].name] | join(","))"' 2>/dev/null)
  count=$(printf '%s\n' "$line" | grep -c .)
  if [ "$count" -gt 0 ]; then
    first=$(printf '%s\n' "$line" | head -1)
    work=$(echo "$first" | cut -d' ' -f1); pr=$(echo "$first" | cut -d' ' -f2-3); label=$(echo "$first" | cut -d' ' -f4)
    [ "$count" -gt 1 ] && { echo "WARNING: $count open pull requests into main (rule: one). All of them:"; printf '%s\n' "$line" | sed 's/^/  /'; }
  fi
fi
if [ -z "$work" ] && git rev-parse --verify -q origin/main >/dev/null; then
  work=$(git for-each-ref --sort=-committerdate --format='%(refname:short)' refs/remotes/origin \
    | grep -v -e '^origin$' -e '^origin/HEAD$' -e '^origin/main$' \
    | while read -r b; do git merge-base --is-ancestor "$b" origin/main || { echo "${b#origin/}"; break; }; done)
  [ -n "$work" ] && pr="(no gh: newest unmerged branch)"
fi

echo "== work branch =="
if [ -z "$work" ]; then
  echo "none open: start a new branch from origin/main (<agent>/p<phase>-<topic>-<x.y>)"
  [ -f "$P" ] && { echo "== PROGRESS.md on origin/main, top entry =="; git show "origin/main:$P" 2>/dev/null | top; }
  exit 0
fi
echo "$work  $pr  ${label:+labels: $label}"
case ",$label," in *,needs-review,*) echo "ACTION: on the PC run review-code on this pull request, fix, merge; then branch from main. A cloud session stops here." ;; esac
[ "$here" != "$work" ] && echo "ACTION: you are on $here; switch: git switch $work && git pull --ff-only"
echo "behind origin/main: $(git rev-list --count "origin/$work..origin/main" 2>/dev/null)"
echo "== PROGRESS.md on origin/$work, top entry =="
git show "origin/$work:$P" 2>/dev/null | top || echo "(no $P on that branch)"
exit 0
