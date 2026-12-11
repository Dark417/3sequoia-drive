#!/bin/sh
# Claude Code hook (UserPromptSubmit and Stop): append the hook's JSON input as one line to
# .chat-log/requests.jsonl. The log is committed (skill project-chat-log). Never blocks.
root=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
mkdir -p "$root/.chat-log" 2>/dev/null || exit 0
input=$(tr -d '\r\n')
[ -n "$input" ] || exit 0
printf '{"ts":"%s","hook":%s}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$input" >> "$root/.chat-log/requests.jsonl" 2>/dev/null
exit 0
