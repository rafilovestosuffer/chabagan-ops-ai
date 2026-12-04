# R17: stop the two API instances and nginx started by start-platform.ps1.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\stop-platform.ps1

. (Join-Path $PSScriptRoot "platform-common.ps1")

# STEP 1: nginx first, so no new request reaches an instance that is shutting down
if (Test-Path $NginxExe) { & $NginxExe -p "$NginxDir\" -c $NginxConf -s stop 2>&1 | Out-Null }

# STEP 2: every recorded process tree, then whatever still listens on the ports (the venv launcher's child)
$pids = Read-Pids
foreach ($name in $pids.Keys) {
    Stop-Tree ([int]$pids[$name])
    Write-Host "stopped $name (pid $($pids[$name]))"
}
foreach ($port in @(8001, 8002, 8080)) {
    $owner = Get-PortOwner $port
    if ($owner) { Stop-Tree $owner; Write-Host "stopped leftover listener on port $port (pid $owner)" }
}

# STEP 3: forget the PIDs so start-platform.ps1 can run again
if (Test-Path $PidFile) { Remove-Item $PidFile }
Write-Host "platform stopped"
