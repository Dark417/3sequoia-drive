#!/bin/sh
# Claude Code Stop hook: do not stop while commits on a work branch are not pushed (AGENTS.md section 8).
input=$(cat)
case "$input" in *'"stop_hook_active":true'*|*'"stop_hook_active": true'*) exit 0 ;; esac
cd "$(git rev-parse --show-toplevel 2>/dev/null)" 2>/dev/null || exit 0
branch=$(git rev-parse --abbrev-ref HEAD 2>/dev/null) || exit 0
case "$branch" in HEAD|main) exit 0 ;; esac   # detached, or main (agents never commit there; the base pushes main itself)
if git rev-parse --verify -q '@{u}' >/dev/null 2>&1; then
  n=$(git rev-list --count '@{u}..HEAD')
else
  n=$(git rev-list --count origin/main..HEAD 2>/dev/null || echo 0)
fi
[ "${n:-0}" -eq 0 ] && exit 0
printf '{"decision":"block","reason":"%s commit(s) on %s are not pushed. Push the branch (AGENTS.md section 8: git push -u origin %s), then stop."}\n' "$n" "$branch" "$branch"
exit 0
