# R17 shared helpers for start-platform.ps1, stop-platform.ps1 and kill-test.ps1 (dot-sourced, not run directly).
# Windows PowerShell 5.1 compatible. Paths are absolute because the repo path contains a space.

$Repo      = Split-Path $PSScriptRoot -Parent
$Backend   = Join-Path $Repo "backend"
$Python    = Join-Path $Backend ".venv\Scripts\python.exe"
$PidFile   = Join-Path $PSScriptRoot ".pids"
$LogDir    = Join-Path $PSScriptRoot ".logs"
$NginxDir  = "C:\tools\nginx"
$NginxExe  = Join-Path $NginxDir "nginx.exe"
$NginxConf = "conf\cha-bagan.conf"        # relative to the nginx prefix, so no space ever reaches nginx
$LbUrl     = "http://127.0.0.1:8080"
$Instances = @(
    @{ Name = "api-1"; Port = 8001 },
    @{ Name = "api-2"; Port = 8002 }
)


function Get-DbPath {
    # One shared SQLite file for both instances (WAL mode): idempotency keys and events live here, so any
    # instance can serve any request. CHA_DB_PATH overrides the default.
    if ($env:CHA_DB_PATH) { return $env:CHA_DB_PATH }
    return (Join-Path $Backend "data\platform.db")
}


function Start-ApiInstance([string]$Name, [int]$Port) {
    # Start one uvicorn instance in the background; the child inherits INSTANCE_NAME and CHA_DB_PATH.
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    $env:INSTANCE_NAME  = $Name
    $env:CHA_DB_PATH    = Get-DbPath
    $env:PYTHONUTF8     = "1"
    $env:CHA_PROCESSING = "worker"   # the API only queues actions; the separate worker applies them (R17)
    $argList = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port")
    $p = Start-Process -FilePath $Python -ArgumentList $argList -WorkingDirectory $Backend -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $LogDir "$Name.out.log") -RedirectStandardError (Join-Path $LogDir "$Name.err.log")
    return $p.Id
}


function Start-Worker([string]$Name) {
    # The outbox worker (python -m app.worker): applies queued actions, sends notifications, expires approvals.
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    $env:WORKER_NAME = $Name
    $env:CHA_DB_PATH = Get-DbPath
    $env:PYTHONUTF8  = "1"
    $p = Start-Process -FilePath $Python -ArgumentList @("-m", "app.worker") -WorkingDirectory $Backend -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $LogDir "$Name.out.log") -RedirectStandardError (Join-Path $LogDir "$Name.err.log")
    return $p.Id
}


function Wait-Ready([int]$Port, [int]$Seconds = 40) {
    # Poll the instance's own /api/readyz until it answers 200 (store reachable and writable).
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://127.0.0.1:$Port/api/readyz"
            if ($r.StatusCode -eq 200) { return $true }
        } catch { Start-Sleep -Milliseconds 500 }
    }
    return $false
}


function Get-PortOwner([int]$Port) {
    # The PID that really listens on the port (the venv python.exe launcher starts a child interpreter).
    $c = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { return [int]$c.OwningProcess }
    return $null
}


function Stop-Tree([int]$ProcessId) {
    # Kill a process and its children; ignore "not found" so stopping twice is harmless.
    & taskkill.exe /F /T /PID $ProcessId 2>&1 | Out-Null
}


function Read-Pids {
    if (-not (Test-Path $PidFile)) { return @{} }
    $obj = Get-Content $PidFile -Raw | ConvertFrom-Json
    $h = @{}
    foreach ($prop in $obj.PSObject.Properties) { $h[$prop.Name] = $prop.Value }
    return $h
}


function Write-Pids([hashtable]$Pids) {
    $Pids | ConvertTo-Json | Set-Content -Path $PidFile -Encoding ASCII
}


function Invoke-Api([string]$Method, [string]$Url, $Body = $null, [hashtable]$Headers = @{}) {
    # One HTTP call that never throws: returns status, serving instance (from nginx headers), latency and parsed body.
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $status = 0; $servedBy = ""; $upstream = ""; $text = ""
    $params = @{ Method = $Method; Uri = $Url; UseBasicParsing = $true; TimeoutSec = 30; Headers = $Headers }
    if ($null -ne $Body) { $params.Body = ($Body | ConvertTo-Json -Depth 10); $params.ContentType = "application/json" }
    try {
        $r = Invoke-WebRequest @params
        $status = [int]$r.StatusCode; $text = $r.Content
        $servedBy = $r.Headers["X-Served-By"]; $upstream = $r.Headers["X-Upstream"]
    } catch {
        $resp = $_.Exception.Response
        if ($resp) {
            $status = [int]$resp.StatusCode
            $servedBy = $resp.Headers["X-Served-By"]; $upstream = $resp.Headers["X-Upstream"]
            $text = (New-Object System.IO.StreamReader($resp.GetResponseStream())).ReadToEnd()
        } else { $text = $_.Exception.Message }
    }
    $sw.Stop()
    $json = $null
    try { $json = $text | ConvertFrom-Json } catch { }
    return [pscustomobject]@{ Status = $status; ServedBy = "$servedBy"; Upstream = "$upstream"; Ms = $sw.ElapsedMilliseconds; Json = $json; Text = $text }
}
