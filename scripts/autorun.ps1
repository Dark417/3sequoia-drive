<#
  Unattended loop: one fresh Claude Code process per task, verified by this script, not by the agent.
  Usage:  pwsh scripts/autorun.ps1 -Phase P0 [-MaxHours 4] [-MaxRetries 2]
  Stop:   create a file named STOP in the repo root (the loop ends after the current task).
  NOT TESTED YET: copied from g-rainierdrive (2026-12-10) with the check command changed. Run it once while watching before trusting it.
#>
param(
  [Parameter(Mandatory = $true)][string]$Phase,
  [double]$MaxHours = 4,
  [int]$MaxRetries = 2
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$tasksPath = Join-Path $root '.agents/state/tasks.json'
$logDir = Join-Path $root 'reports/autorun'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
if (-not (Test-Path $tasksPath)) { Write-Host "No $tasksPath. Generate tasks first."; exit 1 }
if (git status --porcelain) { Write-Host 'Working tree is not clean. Commit or stash first.'; exit 1 }

$branch = "phase/$Phase"
git switch $branch 2>$null
if ($LASTEXITCODE -ne 0) { git switch -c $branch }

$start = Get-Date
$retries = @{}
function Read-Tasks { (Get-Content $tasksPath -Raw | ConvertFrom-Json).tasks }
function Set-Blocked([string]$id, [string]$why) {
  $doc = Get-Content $tasksPath -Raw | ConvertFrom-Json
  foreach ($t in $doc.tasks) { if ($t.id -eq $id) { $t.status = 'blocked'; $t.notes = $why } }
  $doc | ConvertTo-Json -Depth 20 | Set-Content $tasksPath -Encoding utf8
  git add $tasksPath; git commit -m "${id}: blocked by autorun" | Out-Null
}

while ($true) {
  if (Test-Path (Join-Path $root 'STOP')) { Write-Host 'STOP file found.'; break }
  if (((Get-Date) - $start).TotalHours -ge $MaxHours) { Write-Host 'Time budget used.'; break }

  $tasks = Read-Tasks
  $done = @($tasks | Where-Object { $_.passes } | ForEach-Object { $_.id })
  $task = $tasks | Where-Object {
    $_.phase -eq $Phase -and -not $_.passes -and $_.status -ne 'blocked' -and
    (@($_.depends) | Where-Object { $_ -and ($done -notcontains $_) }).Count -eq 0
  } | Select-Object -First 1
  if (-not $task) { Write-Host "No runnable task left in $Phase."; break }

  $model = if ($task.tier -eq 'hard') { 'opus' } else { 'sonnet' }
  $id = $task.id
  $before = git rev-parse HEAD
  Write-Host "[$(Get-Date -Format HH:mm)] $id ($model): $($task.title)"

  $goal = "/goal Use the implementer agent rules in .claude/agents/implementer.md. " +
          "Task $id in .agents/state/tasks.json has passes=true, ``python scripts/verify.py`` exits 0 in your own output, " +
          "and a commit whose message starts with '${id}:' exists. Change no other task. " +
          "Or stop after 40 turns and leave passes=false with notes."
  claude -p $goal --model $model --permission-mode auto --output-format stream-json --verbose `
    | Out-File -FilePath (Join-Path $logDir "$id-$(Get-Date -Format yyMMdd-HHmm).jsonl") -Encoding utf8

  # Independent check: the script decides, not the agent.
  python scripts/verify.py
  $ok = ($LASTEXITCODE -eq 0) -and ((Read-Tasks | Where-Object { $_.id -eq $id }).passes -eq $true)
  if ($ok) { continue }

  git restore --staged . 2>$null; git restore . 2>$null
  if ((git rev-parse HEAD) -ne $before) { git revert --no-edit "$before..HEAD" | Out-Null }
  $retries[$id] = 1 + [int]$retries[$id]
  Write-Host "  failed (attempt $($retries[$id]))"
  if ($retries[$id] -gt $MaxRetries) { Set-Blocked $id "autorun: failed $($retries[$id]) times; see reports/autorun" }
}

Write-Host 'Running playtester and evaluator.'
claude -p "Use the playtester agent to run a full playtest for phase $Phase and write the report." `
  --model sonnet --permission-mode auto | Out-File (Join-Path $logDir "playtest-$Phase.txt") -Encoding utf8
New-Item -ItemType Directory -Force -Path (Join-Path $root 'reports/eval') | Out-Null
claude -p "Use the evaluator agent to review phase $Phase. Print its full verdict." `
  --model fable --permission-mode auto | Out-File (Join-Path $root "reports/eval/$Phase.md") -Encoding utf8
Write-Host "Done. Read reports/eval/$Phase.md and the newest reports/playtest folder."
