<#
.SYNOPSIS
PERF-004 Soak Suite
Long-running test to detect memory/handle leaks.

.USAGE
pwsh scripts/perf/perf_soak.ps1 -Hours 2
#>

param(
    [string]$BaseUrl = "http://127.0.0.1:7000",
    [string]$UmkRoot = $env:UMK_ROOT,
    [string]$OutDir,
    [double]$Hours = 2
)

$ScriptDir = Split-Path $MyInvocation.MyCommand.Path
. (Join-Path $ScriptDir "..\common\TestUtils.ps1")

$ctx = Init-Suite "PERF-SOAK" $BaseUrl $UmkRoot $OutDir

# Simply call perf_load with long duration and lower concurrency
# We reuse the logic but wrapper it as a "Soak" suite
$seconds = [int]($Hours * 3600)
$concurrency = 5 # Lower concurrency for soak

Write-Step "Starting Soak Test ($Hours hours / $seconds seconds)..."

# Invoke the load script as a module or subprocess? Subprocess is cleaner to avoid scope pollution in long run.
$loadScript = Join-Path $ScriptDir "perf_load.ps1"

try {
    $p = Start-Process -FilePath "pwsh" -ArgumentList @(
        $loadScript, "-BaseUrl", $BaseUrl, "-UmkRoot", $UmkRoot, "-OutDir", $OutDir, "-Concurrency", "$concurrency", "-DurationSec", "$seconds"
    ) -PassThru -NoNewWindow -Wait
    
    if ($p.ExitCode -eq 0) {
        Add-Result $ctx "SOAK-001" "PASS" "Example Soak Completed (Delegated to perf_load)"
    }
    else {
        Add-Result $ctx "SOAK-001" "FAIL" "Soak process failed exit code $($p.ExitCode)"
    }
}
catch {
    Add-Result $ctx "SOAK-001" "FAIL" "Exception launching soak: $_"
}

Finish-Suite $ctx
