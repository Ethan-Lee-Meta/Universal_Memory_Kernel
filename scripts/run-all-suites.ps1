<#
.SYNOPSIS
Master Harness for UMK Enhanced Test Suites.
Executes PERF, SEC, COMPAT, OBS, and FI suites sequentially.

.USAGE
pwsh scripts/run-all-suites.ps1 -BaseUrl http://127.0.0.1:7000 -IncludeSoak
#>

param(
    [string]$BaseUrl = "http://127.0.0.1:7000",
    [string]$UmkRoot = $env:UMK_ROOT,
    [string]$OutDir,
    [switch]$IncludeSoak,
    [switch]$ExitOnFail
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir

function Get-RelPath([string]$p) {
    if (-not $p) { return $p }
    try {
        $root = (Resolve-Path $RepoRoot).Path.TrimEnd("\", "/")
        $abs = (Resolve-Path $p).Path
        $rootUri = New-Object System.Uri(($root + [IO.Path]::DirectorySeparatorChar))
        $pathUri = New-Object System.Uri($abs)
        $rel = $rootUri.MakeRelativeUri($pathUri).ToString()
        $rel = [System.Uri]::UnescapeDataString($rel)
        return $rel -replace "/", [IO.Path]::DirectorySeparatorChar
    }
    catch {
        return $p
    }
}

# --- Setup Shared Output ---
if (-not $OutDir) {
    if ($UmkRoot) {
        $OutDir = Join-Path $UmkRoot "out\suite_run_$(Get-Date -Format 'yyyyMMdd_HHmmss')"
    }
    else {
        $OutDir = Join-Path $PWD "out\suite_run_$(Get-Date -Format 'yyyyMMdd_HHmmss')"
    }
}

if (-not (Test-Path $OutDir)) { New-Item -ItemType Directory -Force -Path $OutDir | Out-Null }

Write-Host "=== UMK MASTER TEST HARNESS ===" -ForegroundColor Cyan
Write-Host "BaseUrl: $BaseUrl"
Write-Host "OutDir:  $(Get-RelPath $OutDir)"
Write-Host ""

$suites = @(
    @{ Name = "PERF-BENCH"; Script = "perf\perf_benchmark.ps1"; Args = @{} },
    @{ Name = "PERF-LOAD"; Script = "perf\perf_load.ps1"; Args = @{ Concurrency = 10; DurationSec = 30 } }, # Quick smoke load
    @{ Name = "SEC-SUITE"; Script = "security\sec_suite.ps1"; Args = @{} },
    @{ Name = "COMPAT"; Script = "compat\compat_golden.ps1"; Args = @{} },
    @{ Name = "OBS-SUITE"; Script = "obs\obs_suite.ps1"; Args = @{} },
    @{ Name = "FI-SUITE"; Script = "fault\fault_suite.ps1"; Args = @{} }
)

if ($IncludeSoak) {
    $suites += @{ Name = "PERF-SOAK"; Script = "perf\perf_soak.ps1"; Args = @("-Hours", "0.1") } # Short soak for harness check
}

$results = @()
$overallSuccess = $true

foreach ($s in $suites) {
    $scriptPath = Join-Path $ScriptDir $s.Script
    Write-Host ">>> STARTING SUITE: $($s.Name) <<<" -ForegroundColor Yellow
    
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    try {
        # Prepare execution args
        $effRoot = if ($UmkRoot) { $UmkRoot } else { $PWD.Path }
        
        # Execute using named common args + splatted suite args
        $suiteArgs = $s.Args

        & $scriptPath -BaseUrl $BaseUrl -OutDir $OutDir -UmkRoot $effRoot @suiteArgs
        
        if ($LASTEXITCODE -eq 0) {
            $status = "PASS"
            Write-Host ">>> SUITE PASSED: $($s.Name) ($($sw.Elapsed.TotalSeconds.ToString('N1'))s) <<<`n" -ForegroundColor Green
        }
        else {
            $status = "FAIL"
            $overallSuccess = $false
            Write-Host ">>> SUITE FAILED: $($s.Name) (ExitCode: $LASTEXITCODE) <<<`n" -ForegroundColor Red
            if ($ExitOnFail) { break }
        }
    }
    catch {
        $status = "CRASH"
        $overallSuccess = $false
        Write-Host ">>> SUITE CRASHED: $($s.Name) - $_ <<<`n" -ForegroundColor Red
        if ($ExitOnFail) { break }
    }
    
    $results += [pscustomobject]@{
        Suite       = $s.Name
        Status      = $status
        DurationSec = $sw.Elapsed.TotalSeconds
    }
}

# --- Summary Report ---
Write-Host "=== HARNESS SUMMARY ===" -ForegroundColor Cyan
$results | Format-Table -AutoSize

$reportPath = Join-Path $OutDir "harness_summary.json"
$results | ConvertTo-Json | Set-Content -Path $reportPath

if ($overallSuccess) {
    Write-Host "OVERALL STATUS: PASS" -ForegroundColor Green
    exit 0
}
else {
    Write-Host "OVERALL STATUS: FAIL" -ForegroundColor Red
    exit 1
}
