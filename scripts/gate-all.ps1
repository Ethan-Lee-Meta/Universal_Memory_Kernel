[CmdletBinding()]
param(
    [string] $BaseUrl = $env:UMK_BASE_URL,
    [string] $UmkRoot = $env:UMK_ROOT,
    [int]    $TimeoutSec = [int]($env:UMK_TIMEOUT_SEC),
    [int]    $WaitSec = [int]($env:UMK_WAIT_SEC),
    [switch] $NoStrict,
    [switch] $ContinueOnFail,
    [string] $OutDir
)

function Fail([string]$Msg, [int]$Code = 2) {
    Write-Host "[ERROR] $Msg" -ForegroundColor Red
    exit $Code
}

if ([string]::IsNullOrWhiteSpace($BaseUrl)) { Fail "Missing -BaseUrl (or env UMK_BASE_URL)" }
if ([string]::IsNullOrWhiteSpace($UmkRoot)) { Fail "Missing -UmkRoot (or env UMK_ROOT)" }

if ($WaitSec -le 0) { $WaitSec = 10 }

$runner = "scripts/gate/runners/umk_gate_runner_strict.py"
$health = "scripts/check-health.py"
if (-not (Test-Path $runner)) { Fail "Gate runner not found: $runner" }
if (-not (Test-Path $health)) { Fail "Health check script not found: $health" }

if ([string]::IsNullOrWhiteSpace($OutDir)) {
    $runTs = (Get-Date).ToUniversalTime().ToString("yyyyMMdd_HHmmss")
    $OutDir = Join-Path "artifacts/gate_runs" $runTs
}

$logDir = Join-Path $OutDir "logs"
$screenDir = Join-Path $OutDir "screenshots"
New-Item -ItemType Directory -Force $logDir, $screenDir | Out-Null

# Save executed command
$cmdLines = @()
$cmdLines += "UTC: " + (Get-Date).ToUniversalTime().ToString("s") + "Z"
$cmdLines += "UMK_BASE_URL=$BaseUrl"
$cmdLines += "UMK_ROOT=$UmkRoot"
$cmdLines += "WAIT_SEC=$WaitSec"
$cmdLines | Set-Content -Encoding UTF8 (Join-Path $logDir "gate_command.txt")

Write-Host "[INFO] out-dir: $OutDir"
Write-Host "[INFO] logs:    $logDir"

# Preflight: wait for health
Write-Host "[INFO] health precheck: GET $($BaseUrl.TrimEnd('/'))/v1/health (wait ${WaitSec}s)"
$healthStdout = Join-Path $logDir "health_stdout.txt"
$healthStderr = Join-Path $logDir "health_stderr.txt"

$hcArgs = @(
    $health,
    "--base-url", $BaseUrl,
    "--wait-sec", "$WaitSec",
    "--timeout-sec", "3"
)

$hc = Start-Process -FilePath "python" -ArgumentList $hcArgs -NoNewWindow -PassThru `
    -RedirectStandardOutput $healthStdout -RedirectStandardError $healthStderr
$hc.WaitForExit()

if ($hc.ExitCode -ne 0) {
    Write-Host "[BLOCKED] server not reachable or /v1/health not OK. See: $healthStderr" -ForegroundColor Yellow
    Write-Host "[HINT] start UMK server and ensure GET /v1/health returns 200." -ForegroundColor Yellow
    exit 3
}

Write-Host "[INFO] running strict gate runner..."

# Build runner argument list
$argsList = @(
    $runner,
    "--base-url", $BaseUrl,
    "--umk-root", $UmkRoot,
    "--out-dir", $OutDir
)

if (-not $NoStrict) { $argsList += "--strict" }
if ($ContinueOnFail) { $argsList += "--continue-on-fail" }
if ($TimeoutSec -gt 0) { $argsList += @("--timeout-sec", "$TimeoutSec") }

$stdoutPath = Join-Path $logDir "runner_stdout.txt"
$stderrPath = Join-Path $logDir "runner_stderr.txt"

$proc = Start-Process -FilePath "python" -ArgumentList $argsList -NoNewWindow -PassThru `
    -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath
$proc.WaitForExit()
$rc = $proc.ExitCode

if ($rc -ne 0) {
    Write-Host "[FAIL] Gate runner exited with code: $rc" -ForegroundColor Red
    Write-Host "[FAIL] See: $stderrPath" -ForegroundColor Red
}
else {
    Write-Host "[PASS] Gate runner completed with code 0" -ForegroundColor Green
}

if (Test-Path (Join-Path $OutDir "gate_report.json")) {
    Write-Host "[INFO] gate_report.json: $(Join-Path $OutDir 'gate_report.json')"
}
if (Test-Path (Join-Path $OutDir "env.json")) {
    Write-Host "[INFO] env.json:         $(Join-Path $OutDir 'env.json')"
}

exit $rc
