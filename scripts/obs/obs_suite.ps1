<#
.SYNOPSIS
OBS Suite (Observability)
Verifies Metrics schema and Log Correlation (Request ID tracing).

.USAGE
pwsh scripts/obs/obs_suite.ps1
#>

param(
    [string]$BaseUrl = "http://127.0.0.1:7000",
    [string]$UmkRoot = $env:UMK_ROOT,
    [string]$OutDir
)

$ScriptDir = Split-Path $MyInvocation.MyCommand.Path
. (Join-Path $ScriptDir "..\common\TestUtils.ps1")

$ctx = Init-Suite "OBS-SUITE" $BaseUrl $UmkRoot $OutDir

# --- OBS-001: Metrics Schema ---
Write-Step "OBS-001: Metrics Schema"
$r = Invoke-Http "GET" "$($ctx.BaseUrl)/v1/metrics" @{} $null 10
if ($r.status -eq 200) {
    $j = Convert-JsonSafely $r.body
    $d = $j.data
    
    $ok = $true
    if (-not $d.counters) { Write-Warn "Metrics missing counters"; $ok = $false }
    if (-not $d.gauges) { Write-Warn "Metrics missing gauges"; $ok = $false }
    if (-not $d.histograms) { Write-Warn "Metrics missing histograms"; $ok = $false }
    
    if ($ok) { Add-Result $ctx "OBS-METRICS-SCHEMA" "PASS" "Schema OK" }
    else { Add-Result $ctx "OBS-METRICS-SCHEMA" "FAIL" "Incomplete Schema" }
}
else {
    Add-Result $ctx "OBS-METRICS-SCHEMA" "FAIL" "HTTP $($r.status)"
}

# --- OBS-002: Log Correlation ---
Write-Step "OBS-002: Log Correlation"
# 1. Cause a verifiable trace
$traceId = "obs_trace_$(NowStamp)"
$r = Invoke-Http "GET" "$($ctx.BaseUrl)/v1/capabilities" @{ "X-Request-Id" = $traceId } $null 10

if ($r.status -eq 200) {
    # 2. Grep log file
    # We trace logs to out/logs/umk.jsonl? Or does server write to stdout?
    # Runner captures stdout to `logs/gate_runner.stdout.txt` but that's runner's log.
    # We need SERVER logs. Assuming server logs to files or we can't test this cheaply.
    # For MVP: If we can't pinpoint server log file easily, we might SKIP or warn.
    # The requirement says "logs/umk.jsonl".
    
    # $logFile = ... (Unavailable via BaseUrl)
    # Assuming UMK_ROOT/logs/umk.jsonl or logs/umk.jsonl relative to cwd?
    $logFilePath = Join-Path (Get-Abs $UmkRoot) "logs\umk.jsonl"
    $deadline = (Get-Date).AddSeconds(5)
    $found = $false
    while ((Get-Date) -lt $deadline) {
        if (Test-Path $logFilePath) {
            $found = Select-String -Pattern $traceId -Path $logFilePath -SimpleMatch -Quiet
            if ($found) { break }
        }
        Start-Sleep -Milliseconds 200
    }

    if ($found) {
        Add-Result $ctx "OBS-LOG-TRACE" "PASS" "Found traceId $traceId in $(Get-RelPath $logFilePath)"
    }
    else {
        Add-Result $ctx "OBS-LOG-TRACE" "FAIL" "TraceId $traceId NOT found in $(Get-RelPath $logFilePath)"
    }
}

Finish-Suite $ctx
