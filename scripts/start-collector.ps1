# Start the native OpenTelemetry Collector (otelcol-contrib 0.111.0) with the platform pipeline (R7).
#   .\scripts\start-collector.ps1            # replica A: OTLP 4317/4318, scrapes http://127.0.0.1:8010/api/metrics
#   .\scripts\start-collector.ps1 -ReplicaB  # replica B on 14317/14318 (split tail sampler fault)
# The binary is not in the repo: download otelcol-contrib_0.111.0_windows_amd64.tar.gz from
# https://github.com/open-telemetry/opentelemetry-collector-releases/releases/tag/v0.111.0 and unpack it to C:\tools\otelcol.
param(
    [switch]$ReplicaB,
    [string]$Exe = "C:\tools\otelcol\otelcol-contrib.exe"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path $Exe)) {
    throw "Collector binary not found at $Exe (see the download note at the top of this script)."
}
$configArgs = @("--config", (Join-Path $root "deploy\otel-collector.yaml"))
if ($ReplicaB) {
    $configArgs += @("--config", (Join-Path $root "deploy\otel-collector-b.yaml"))
}
& $Exe validate @configArgs
if ($LASTEXITCODE -ne 0) { throw "Collector config is invalid." }
& $Exe @configArgs
