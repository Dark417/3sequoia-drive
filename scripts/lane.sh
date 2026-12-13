#!/bin/sh
# Parallel lanes: one git worktree + one branch + one draft pull request per lane (AGENTS.md, Branches and Sessions).
#   sh scripts/lane.sh new <branch> "<tasks>" "<touches>"   e.g. new claude/p10-hud-10.1 "10.1,10.2" "src/hud/"
#   sh scripts/lane.sh list                                    worktrees and open lanes
#   sh scripts/lane.sh done <branch>                           remove the folder after its pull request merged
# Git for Windows: stop MSYS rewriting 'branch:path' arguments into Windows paths.
MSYS_NO_PATHCONV=1; export MSYS_NO_PATHCONV
set -e
root=$(git rev-parse --show-toplevel)
dir="$(dirname "$root")/$(basename "$root").lanes"
P=.agents/state/PROGRESS.md
case "$1" in
new)
  [ $# -ge 4 ] || { echo 'usage: lane.sh new <branch> "<tasks, comma separated>" "<folders or files it touches>"'; exit 2; }
  br=$2; tasks=$3; touches=$4
  command -v gh >/dev/null || { echo "gh is required to claim a lane"; exit 1; }
  git fetch -q --prune origin
  bodies=$(gh pr list --state open --base main --json headRefName,body --jq '.[] | "\(.headRefName) \((.body // "") | split("\n") | map(select(test("^(Tasks|Touches):"))) | join(" "))"')
  for t in $(echo "$tasks" | tr ',' ' '); do
    hit=$(printf '%s\n' "$bodies" | grep -E "Tasks:.*(^|[ ,])$t([ ,]|$)" || true)
    [ -n "$hit" ] && { echo "task $t is already claimed: $hit"; exit 1; }
  done
  for f in $(echo "$touches" | tr ',' ' '); do
    hit=$(printf '%s\n' "$bodies" | grep -F "$f" || true)
    [ -n "$hit" ] && echo "WARNING: another lane also touches $f: $hit"
  done
  slug=$(echo "$br" | tr '/' '-')
  mkdir -p "$dir"
  git worktree add "$dir/$slug" -b "$br" origin/main
  cd "$dir/$slug"
  first=$(echo "$tasks" | cut -d, -f1)
  entry=$(printf '## %s · lane start · %s\n\n- Status: in progress %s\n- Goal: tasks %s\n- Branch: %s · PR: draft · Base: origin/main@%s\n- Touches: %s\n- Next: task %s\n- For the user: none\n\n' \
    "$(date '+%Y-%m-%d %H:%M')" "$br" "$first" "$tasks" "$br" "$(git rev-parse --short HEAD)" "$touches" "$first")
  awk -v e="$entry" '!d && /^## /{printf "%s\n\n", e; d=1} {print} END{if(!d) printf "\n%s\n", e}' "$P" > "$P.tmp" && mv "$P.tmp" "$P"
  git add "$P" && git commit -q -m "Lane start $br: claim $tasks"
  git push -q -u origin "$br"
  gh pr create --draft --base main --head "$br" --title "$br" \
    --body "$(printf 'Tasks: %s\nTouches: %s\n\nParallel lane. Merge order: whichever is green first; the later lane merges main in and reruns its check.' "$tasks" "$touches")"
  echo "lane ready: $dir/$slug"
  echo "next: open that folder in the tool for this lane, install dependencies (AGENTS.md section 4), then say: continue"
  ;;
list)
  git worktree list
  command -v gh >/dev/null && gh pr list --state open --base main --json number,headRefName,isDraft,body \
    --jq '.[] | "#\(.number) \(.headRefName) \(if .isDraft then "draft" else "open" end) \((.body // "") | split("\n") | map(select(test("^(Tasks|Touches):"))) | join(" · "))"'
  ;;
done)
  [ -n "$2" ] || { echo "usage: lane.sh done <branch>"; exit 2; }
  state=$(gh pr view "$2" --json state --jq .state 2>/dev/null || echo unknown)
  [ "$state" = "MERGED" ] || { echo "pull request for $2 is $state, not MERGED; keeping the folder"; exit 1; }
  git worktree remove "$dir/$(echo "$2" | tr '/' '-')"
  git branch -d "$2" 2>/dev/null || true
  echo "removed lane $2"
  ;;
*) sed -n '2,5p' "$0"; exit 2 ;;
esac
