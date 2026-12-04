# R17: start the platform API as two instances behind nginx on Windows (no Docker).
#   api-1 -> 127.0.0.1:8001, api-2 -> 127.0.0.1:8002, worker-1 (outbox), nginx -> 127.0.0.1:8080, one shared SQLite store.
# Usage (PowerShell, from anywhere):  powershell -ExecutionPolicy Bypass -File scripts\start-platform.ps1
# Needs: backend\.venv (run `cd backend; uv sync` once) and nginx for Windows extracted to C:\tools\nginx.
# Stop with scripts\stop-platform.ps1. PIDs go to scripts\.pids, logs to scripts\.logs (both git-ignored).

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "platform-common.ps1")

# STEP 1: preconditions, with a plain message for each missing piece
if (-not (Test-Path $Python))   { throw "backend\.venv not found: run 'cd backend; uv sync' first." }
if (-not (Test-Path $NginxExe)) { throw "nginx not found at ${NginxExe}: extract nginx for Windows (nginx.org) there." }
if (Test-Path $PidFile)         { throw "scripts\.pids exists: the platform may be running. Run stop-platform.ps1 first." }

# STEP 2: two API instances on the same store (each runs store.init(), which only creates missing tables)
$pids = @{}
foreach ($i in $Instances) {
    if (Get-PortOwner $i.Port) { throw "port $($i.Port) is already in use." }
    $pids[$i.Name] = Start-ApiInstance $i.Name $i.Port
    Write-Host "started $($i.Name) on port $($i.Port) (pid $($pids[$i.Name]))"
}
Write-Pids $pids
foreach ($i in $Instances) {
    if (-not (Wait-Ready $i.Port)) { throw "$($i.Name) did not become ready; see scripts\.logs\$($i.Name).err.log" }
    Write-Host "$($i.Name) ready (GET /api/readyz = 200)"
}

# STEP 2b: the worker runs separately; stopping it fires 14B alert 2 while the API keeps answering
$pids["worker-1"] = Start-Worker "worker-1"
Write-Pids $pids
Write-Host "started worker-1 (pid $($pids['worker-1']))"

# STEP 3: nginx with our config copied under its own prefix (nginx on Windows breaks on paths with spaces)
Copy-Item (Join-Path $Repo "deploy\nginx.conf") (Join-Path $NginxDir $NginxConf) -Force
$test = Start-Process -FilePath $NginxExe -ArgumentList @("-p", "$NginxDir\", "-c", $NginxConf, "-t") -WorkingDirectory $NginxDir -WindowStyle Hidden -Wait -PassThru
if ($test.ExitCode -ne 0) { throw "nginx config test failed: run '$NginxExe -p $NginxDir\ -c $NginxConf -t'" }
$nginx = Start-Process -FilePath $NginxExe -ArgumentList @("-p", "$NginxDir\", "-c", $NginxConf) -WorkingDirectory $NginxDir -WindowStyle Hidden -PassThru
$pids["nginx"] = $nginx.Id
Write-Pids $pids
Start-Sleep -Milliseconds 800

# STEP 4: prove the balancer answers and show which instance served it
$r = Invoke-Api "GET" "$LbUrl/api/readyz"
if ($r.Status -ne 200) { throw "nginx on 8080 did not answer /api/readyz (status $($r.Status)); see $NginxDir\logs\cha-bagan-error.log" }
Write-Host "nginx on $LbUrl -> /api/readyz 200, served by $($r.ServedBy)"
Write-Host ""
Write-Host "Platform up. Point the frontend at the balancer:"
Write-Host "  cd frontend; `$env:API_URL='http://127.0.0.1:8080'; npm run dev"
Write-Host "Kill test: powershell -ExecutionPolicy Bypass -File scripts\kill-test.ps1"
