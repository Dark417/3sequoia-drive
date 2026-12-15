#!/bin/sh
# Session start: where this repo stands against GitHub, which lane (branch) to work on,
# and whether an earlier session was cut off. Read-only apart from `git fetch` and hook install.
# Every tool runs it first (.agents/rules/session-start.md); Claude Code runs it from a SessionStart hook.
# Git for Windows: stop MSYS rewriting 'branch:path' arguments into Windows paths.
MSYS_NO_PATHCONV=1; export MSYS_NO_PATHCONV
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)" || exit 0
P=.agents/state/PROGRESS.md
top() { awk '/^## /{n++} n==1'; }
echo "== session start: git state =="
if [ -d .githooks ] && [ "$(git config core.hooksPath)" != ".githooks" ]; then
  git config core.hooksPath .githooks && echo "installed git hooks from .githooks (core.hooksPath)"
fi
git fetch --quiet --prune origin 2>/dev/null || echo "fetch FAILED: the state below is local only"
here=$(git rev-parse --abbrev-ref HEAD)
dirty=$(git status --porcelain | wc -l | tr -d ' ')
echo "you are on: $here  (uncommitted files: $dirty)"
if git rev-parse --verify -q '@{u}' >/dev/null 2>&1; then
  ahead=$(git rev-list --count '@{u}..HEAD')
  echo "unpushed commits on this branch: $ahead"
  [ "$ahead" -gt 0 ] && echo "ACTION: push them first: git push"
fi
if [ "$dirty" -gt 0 ]; then
  echo "ACTION: interrupted work: $dirty uncommitted file(s) from a session that was cut off."
  echo "        Read 'git diff' and the top Progress entry, run the task's check, then finish the task or commit it as WIP. Never discard them."
  git status --short | head -20 | sed 's/^/        /'
fi

# Lanes: every open pull request into main is one lane. This checkout's lane is the one whose branch it is on.
work=""; pr=""; label=""
if command -v gh >/dev/null 2>&1; then
  lines=$(gh pr list --state open --base main --limit 20 \
    --json number,headRefName,isDraft,labels,updatedAt,body \
    --jq 'sort_by(.updatedAt) | reverse | .[] | "\(.headRefName)|#\(.number) \(if .isDraft then "draft" else "open" end)|\([.labels[].name] | join(","))|\((.body // "") | split("\n") | map(select(test("^(Tasks|Touches):"))) | join(" · "))"' 2>/dev/null)
  count=$(printf '%s\n' "$lines" | grep -c .)
  if [ "$count" -gt 0 ]; then
    echo "== lanes (open pull requests into main): $count =="
    printf '%s\n' "$lines" | awk -F'|' '{printf "  %s  %s  %s  %s\n", $1, $2, ($3==""?"":"labels: "$3), $4}'
    pick=$(printf '%s\n' "$lines" | awk -F'|' -v h="$here" '$1==h')
    [ -z "$pick" ] && [ "$count" -eq 1 ] && pick=$lines
    if [ -z "$pick" ]; then
      echo "ACTION: $count lanes are open and this folder is on '$here', which is none of them."
      echo "        Ask the user which lane this session takes. Each lane has its own folder: sh scripts/lane.sh list"
      exit 0
    fi
    work=$(echo "$pick" | cut -d'|' -f1); pr=$(echo "$pick" | cut -d'|' -f2); label=$(echo "$pick" | cut -d'|' -f3)
  fi
fi
if [ -z "$work" ] && git rev-parse --verify -q origin/main >/dev/null; then
  if [ "$here" != "main" ] && git rev-parse --verify -q "origin/$here" >/dev/null && ! git merge-base --is-ancestor "origin/$here" origin/main; then
    work=$here
  else
    work=$(git for-each-ref --sort=-committerdate --format='%(refname:short)' refs/remotes/origin \
      | grep -v -e '^origin$' -e '^origin/HEAD$' -e '^origin/main$' \
      | while read -r b; do git merge-base --is-ancestor "$b" origin/main || { echo "${b#origin/}"; break; }; done)
  fi
  [ -n "$work" ] && pr="(no gh: newest unmerged branch)"
fi

echo "== this lane =="
if [ -z "$work" ]; then
  echo "none open: start a new branch from origin/main (<agent>/p<phase>-<topic>-<x.y>); for parallel work: sh scripts/lane.sh new"
  [ -f "$P" ] && { echo "== PROGRESS.md on origin/main, top entry =="; git show "origin/main:$P" 2>/dev/null | top; }
  exit 0
fi
echo "$work  $pr  ${label:+labels: $label}"
num=$(echo "$pr" | sed -n 's/^#\([0-9][0-9]*\).*/\1/p')
case ",$label," in
  *,needs-review,*) echo "ACTION: waiting for review on the PC (skill review-code, then needs-fixes or merge). Do not merge from here. Meanwhile: inbox first, then the next todo task; the phase gate limits how far ahead you can go." ;;
  *,needs-fixes,*) echo "ACTION: fix the review findings in $(git ls-tree --name-only "origin/$work" reports/review/ 2>/dev/null | grep "\.md$" | tail -1)${num:+ (pull request #$num)}: verify each, fix, commit 'Fix #${num}: ...', mark it in the report; when all are marked, run the checks and label needs-review." ;;
esac
if [ -z "$label" ] && ! command -v gh >/dev/null 2>&1; then
  rep=$(git ls-tree --name-only "origin/$work" reports/review/ 2>/dev/null | grep '\.md$' | tail -1)
  [ -n "$rep" ] && git show "origin/$work:$rep" | grep -q 'unverified' && \
    echo "ACTION (no gh, so labels are unknown): $rep may hold open findings. Fix them first (verify, fix, 'Fix #<pr>: ...', mark each); new phase work waits."
fi
[ "$here" != "$work" ] && echo "ACTION: you are on $here; switch: git switch $work && git pull --ff-only"
if [ "$here" = "$work" ]; then
  lag=$(git rev-list --count "HEAD..origin/$work" 2>/dev/null)
  [ "${lag:-0}" -gt 0 ] && echo "ACTION: origin/$work has $lag commit(s) you do not have (someone added tasks or instructions): git pull --ff-only (merge if you have local commits; never force)."
fi
echo "behind origin/main: $(git rev-list --count "origin/$work..origin/main" 2>/dev/null)"
# Inbox: instructions and new tasks left by the user or another session (.agents/rules/session-start.md).
I=.agents/state/INBOX.md
for ref in "origin/$work" origin/main; do
  open=$(git show "$ref:$I" 2>/dev/null | awk '/^## /{p = ($0 ~ /open *$/)} p')
  if [ -n "$open" ]; then
    echo "== INBOX on $ref: open entries (do these before the next task; then mark each done) =="
    echo "$open"
    break
  fi
done
echo "== PROGRESS.md on origin/$work, top entry =="
entry=$(git show "origin/$work:$P" 2>/dev/null | top)
[ -n "$entry" ] && echo "$entry" || echo "(no $P on that branch)"
if echo "$entry" | grep -qi 'Status: in progress'; then
  echo "ACTION: the top entry is still 'in progress': the last session stopped mid-task."
  echo "        Compare its steps with the code and 'git log -3'; redo only the steps that are missing."
fi
exit 0
