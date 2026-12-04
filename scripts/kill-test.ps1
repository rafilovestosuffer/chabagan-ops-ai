# R17 kill test: kill api-1 mid-incident and show that the platform keeps serving through nginx on 8080,
# that a replayed action is applied once, and that a re-submitted scenario run with the same key creates no second incident.
# Needs the platform running (scripts\start-platform.ps1). Writes docs\evidence\kill-test-<timestamp>.csv and .txt.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\kill-test.ps1 [-Scenario A] [-PollSeconds 20]

param([string]$Scenario = "A", [int]$PollSeconds = 20, [string]$ActionId = "ACT-1")

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "platform-common.ps1")

$stamp    = Get-Date -Format "yyyyMMdd-HHmmss"
$runKey   = "kill-test-$stamp-run"
$execKey  = "kill-test-$stamp-exec"
$sre      = @{ actor = "kill-test.sre"; role = "sre" }
$rows     = New-Object System.Collections.Generic.List[object]
$clock    = [System.Diagnostics.Stopwatch]::StartNew()
$script:phase = "before-kill"


function Add-Row([string]$Step, [string]$Method, [string]$Path, $R, [string]$Note = "") {
    # One CSV row per request (or per kill/restart event when $R is $null).
    $rows.Add([pscustomobject]@{
        t_ms = $clock.ElapsedMilliseconds; wall = (Get-Date).ToString("o"); phase = $script:phase; step = $Step
        method = $Method; path = $Path; status = $(if ($R) { $R.Status } else { "" })
        served_by = $(if ($R) { $R.ServedBy } else { "" }); upstream = $(if ($R) { $R.Upstream } else { "" })
        latency_ms = $(if ($R) { $R.Ms } else { "" }); note = $Note
    })
}


function Send([string]$Step, [string]$Method, [string]$Path, $Body = $null, [hashtable]$Headers = @{}, [string]$Base = $LbUrl) {
    $r = Invoke-Api $Method "$Base$Path" $Body $Headers
    Add-Row $Step $Method $Path $r
    return $r
}


function Stop-Api1 {
    # Kill api-1 hard: the recorded process tree and whatever still listens on 8001.
    $pids = Read-Pids
    if ($pids["api-1"]) { Stop-Tree ([int]$pids["api-1"]) }
    $owner = Get-PortOwner 8001
    if ($owner) { Stop-Tree $owner }
    $script:phase = "after-kill"
    Add-Row "kill" "-" "api-1" $null "taskkill /F /T api-1 (pid $($pids['api-1']), listener $owner)"
}


function Restart-Api1 {
    # Bring api-1 back so the platform is whole again, and record that it rejoins the rotation.
    $pids = Read-Pids
    $pids["api-1"] = Start-ApiInstance "api-1" 8001
    Write-Pids $pids
    $ready = Wait-Ready 8001
    $script:phase = "after-restart"
    Add-Row "restart" "-" "api-1" $null "api-1 restarted (pid $($pids['api-1'])), ready=$ready"
}


# STEP 1: preconditions and a fast, deterministic reasoning adapter (restored at the end)
foreach ($i in $Instances) { if (-not (Get-PortOwner $i.Port)) { throw "$($i.Name) is not running: run scripts\start-platform.ps1" } }
$cfg = Send "config-read" "GET" "/api/config"
$previousAdapter = $cfg.Json.agent.reasoning_adapter
Send "config-rules" "POST" "/api/config" ($sre + @{ key = "reasoning_adapter"; value = "rules" }) | Out-Null

# STEP 2: start an incident through the balancer and approve its action (scenario A holds for human approval)
$run = Send "scenario-run" "POST" "/api/scenarios/$Scenario/run" @{ reading = "corrected"; actor = "kill-test" } @{ "Idempotency-Key" = $runKey }
if ($run.Status -ne 200) { throw "scenario run failed: $($run.Status) $($run.Text)" }
$incId = $run.Json.id
Send "approve" "POST" "/api/incidents/$incId/approvals" ($sre + @{ action_id = $ActionId; decision = "approve"; rationale = "kill test: author confirmed the change was a mistake" }) | Out-Null

# STEP 3: poll every 500 ms for $PollSeconds; kill api-1 at 2 s, then execute twice with one key and re-submit the run
$ticks = [int]($PollSeconds * 2)
$exec1 = $null; $exec2 = $null; $rerun = $null
for ($t = 0; $t -lt $ticks; $t++) {
    $tickStart = $clock.ElapsedMilliseconds
    if ($t -eq 4)  { Stop-Api1 }
    if ($t -eq 6)  { $exec1 = Send "execute-1" "POST" "/api/incidents/$incId/actions" ($sre + @{ action_id = $ActionId; idempotency_key = $execKey }) }
    if ($t -eq 8)  { $exec2 = Send "execute-2" "POST" "/api/incidents/$incId/actions" ($sre + @{ action_id = $ActionId; idempotency_key = $execKey }) }
    if ($t -eq 10) { $rerun = Send "scenario-rerun" "POST" "/api/scenarios/$Scenario/run" @{ reading = "corrected"; actor = "kill-test" } @{ "Idempotency-Key" = $runKey } }
    if ($t -eq 12) { Send "direct-api-1" "GET" "/api/healthz" $null @{} "http://127.0.0.1:8001" | Out-Null; Send "direct-api-2" "GET" "/api/readyz" $null @{} "http://127.0.0.1:8002" | Out-Null }
    Send "poll" "GET" "/api/incidents/$incId" | Out-Null
    $wait = 500 - ($clock.ElapsedMilliseconds - $tickStart)
    if ($wait -gt 0) { Start-Sleep -Milliseconds $wait }
}

# STEP 4: restart api-1 and poll 8 more times to show it back in rotation
Restart-Api1
for ($t = 0; $t -lt 8; $t++) { Send "poll" "GET" "/api/incidents/$incId" | Out-Null; Start-Sleep -Milliseconds 500 }

# STEP 5: count the side effects in the shared audit trail, then restore the adapter
$hist = Send "history" "GET" "/api/history/$incId"
$executed = @($hist.Json.events | Where-Object { $_.event_type -eq "action_executed" }).Count
$replayed = @($hist.Json.events | Where-Object { $_.event_type -eq "action_replayed" }).Count
Send "config-restore" "POST" "/api/config" ($sre + @{ key = "reasoning_adapter"; value = $previousAdapter }) | Out-Null

# STEP 6: summarise the requests made through the balancer after the kill, write the evidence
$afterKill = @($rows | Where-Object { $_.phase -eq "after-kill" -and $_.method -ne "-" -and $_.path -notlike "/api/healthz" -and $_.path -notlike "/api/readyz" })
$ok        = @($afterKill | Where-Object { [int]$_.status -ge 200 -and [int]$_.status -lt 300 }).Count
$failed    = @($afterKill | Where-Object { [int]$_.status -eq 0 -or [int]$_.status -ge 500 }).Count
$servedBy  = ($afterKill | Group-Object served_by | ForEach-Object { "$($_.Name) x$($_.Count)" }) -join ", "
$retried   = @($afterKill | Where-Object { $_.upstream -like "*8001*" }).Count
$rejoined  = @($rows | Where-Object { $_.phase -eq "after-restart" -and $_.served_by -eq "api-1" }).Count
$sameInc   = ($rerun -and $rerun.Json.id -eq $incId)
$evDir = Join-Path $Repo "docs\evidence"
New-Item -ItemType Directory -Force -Path $evDir | Out-Null
$csv = Join-Path $evDir "kill-test-$stamp.csv"
$rows | Export-Csv -Path $csv -NoTypeInformation -Encoding UTF8
$summary = "kill-test $stamp scenario $Scenario incident ${incId}: after api-1 was killed, $($afterKill.Count) requests via 8080 " +
    "(ok $ok, failed $failed), served by: $servedBy; requests that first tried dead api-1 and were retried on api-2: $retried; " +
    "execute-1 status $($exec1.Status) replayed=$($exec1.Json.replayed), execute-2 status $($exec2.Status) replayed=$($exec2.Json.replayed); " +
    "action_executed events = $executed, action_replayed events = $replayed; scenario re-run with the same key -> same incident: $sameInc; " +
    "api-1 served $rejoined of 8 polls after restart"
Set-Content -Path (Join-Path $evDir "kill-test-$stamp.txt") -Value $summary -Encoding UTF8
Write-Host $summary
Write-Host "evidence: $csv"
Write-Host "frontend through the balancer: cd frontend; `$env:API_URL='http://127.0.0.1:8080'; npm run dev"
if ($executed -ne 1 -or $failed -ne 0) { exit 1 }
