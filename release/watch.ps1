# Run from a private session with the rehearsal profile loaded.
param([int]$Seconds = 60, [switch]$Once)
$ErrorActionPreference = "Stop"
if (!$BnbState -or !$env:FRONTEND_URL -or $Seconds -lt 10) {throw 'Load the rehearsal environment and use an interval >= 10s'}
do {
    $line = python "$PSScriptRoot/probe.py"
    $failed = $LASTEXITCODE -ne 0
    Add-Content -LiteralPath "$BnbState/monitor.jsonl" -Value $line
    if ($failed) { Write-Warning "Django BnB readiness failure. Check monitor.jsonl." }
    if ($Once) { if ($failed) {throw 'Probe failed'}; break }
    Start-Sleep -Seconds $Seconds
} while ($true)
