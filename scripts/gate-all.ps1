<# 
UMK Gate Suite - Enhanced, Executable Test Harness (PowerShell)

Goals
- Single-file harness: preflight + strict gate runner + contract/boundary probes + optional load/soak
- Evidence-first: everything written to OutDir (responses, headers, logs, summaries)
- SSOT-aligned expectations: envelope/error/idempotency semantics are validated by the strict python gate runner.
  This harness adds:
    * service readiness & environment capture
    * OpenAPI-driven contract probes (where possible)
    * boundary/negative probes for every endpoint (missing/invalid body) to validate envelope + error shape
    * optional load/soak tests on safe GET endpoints

Usage (PowerShell 7+ recommended)
  pwsh ./gate-all.enhanced.ps1 -BaseUrl http://127.0.0.1:7000 -UmkRoot E:\UMK_ROOT -TimeoutSec 60 -WaitSec 10 -Strict -IncludeBoundary -IncludeLoad -Concurrency 25 -LoadSeconds 60

Exit codes
  0  PASS (all enabled suites passed)
  1  FAIL (one or more enabled suites failed)
  2  ERROR (misconfiguration / preflight failure)

Notes
- The harness tries to discover a strict python runner under common repo paths. You can override via -RunnerPath.
- If python runner is not found (or -SkipStrictRunner), the harness still runs preflight + probes and can be used as a smoke harness,
  but it will mark overall status as FAIL by default unless -AllowRunnerMissing is set.
#>

[CmdletBinding()]
param(
  # --- Core ---
  [string] $BaseUrl = $(if ($env:UMK_BASE_URL) { $env:UMK_BASE_URL } else { "http://127.0.0.1:7000" }),
  [string] $UmkRoot = $env:UMK_ROOT,
  [string] $RepoRoot = $(Split-Path -Parent $PSScriptRoot),

  # --- Output ---
  [string] $OutDir,
  [switch] $ContinueOnFail,
  [switch] $JsonLogs,

  # --- Timing ---
  [int] $TimeoutSec = $(if ($env:UMK_TIMEOUT_SEC) { [int]$env:UMK_TIMEOUT_SEC } else { 60 }),
  [int] $WaitSec = $(if ($env:UMK_WAIT_SEC) { [int]$env:UMK_WAIT_SEC } else { 10 }),

  # --- Strict Runner (P0 E2E) ---
  [switch] $Strict,
  [switch] $SkipStrictRunner,
  [switch] $AllowRunnerMissing,
  [string] $PythonExe = $(if ($env:UMK_PYTHON) { $env:UMK_PYTHON } else { "python" }),
  [string] $RunnerPath,
  [string[]] $RunnerArgs = @(),

  # --- Contract/Boudary Probes ---
  [switch] $IncludeContract,
  [switch] $IncludeBoundary,

  # --- Load/Soak (safe GET endpoints only) ---
  [switch] $IncludeLoad,
  [int] $Concurrency = 20,
  [int] $LoadSeconds = 30,
  [int] $SoakMinutes = 0,

  # --- Network ---
  [int] $HttpTimeoutSec = 30
)

if (-not $PSBoundParameters.ContainsKey("Strict")) { $Strict = $true }
if (-not $PSBoundParameters.ContainsKey("IncludeContract")) { $IncludeContract = $true }
if (-not $PSBoundParameters.ContainsKey("IncludeBoundary")) { $IncludeBoundary = $true }

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# --- Fix: Force ignore proxy for localhost tests ---
$Env:HTTP_PROXY = ""
$Env:HTTPS_PROXY = ""
$Env:ALL_PROXY = ""
$Env:NO_PROXY = "*"
# -------------------------------------------------

# ---------- Utilities ----------

function NowStamp() { return (Get-Date).ToString("yyyyMMdd_HHmmss") }

function New-DirectoryIfMissing([string]$Path) {
  if (-not $Path -or $Path.Trim() -eq "") { return }
  if (-not (Test-Path $Path)) { New-Item -ItemType Directory -Force -Path $Path | Out-Null }
}

function Write-Step([string]$Msg) { Write-Host ("[STEP] " + $Msg) -ForegroundColor Cyan }
function Write-Info([string]$Msg) { Write-Host ("[INFO] " + $Msg) -ForegroundColor Gray }
function Write-Warn([string]$Msg) { Write-Host ("[WARN] " + $Msg) -ForegroundColor Yellow }
function Write-Fail([string]$Msg) { Write-Host ("[FAIL] " + $Msg) -ForegroundColor Red }

function Fail([string]$Msg, [int]$Code = 2) {
  Write-Fail $Msg
  exit $Code
}

function Save-Text([string]$Path, [string]$Text) {
  New-DirectoryIfMissing (Split-Path -Parent $Path)
  [IO.File]::WriteAllText($Path, $Text, [Text.Encoding]::UTF8)
}

function Save-Json([string]$Path, $Obj) {
  New-DirectoryIfMissing (Split-Path -Parent $Path)
  $json = $Obj | ConvertTo-Json -Depth 50
  Save-Text $Path $json
}

function Get-Abs([string]$p) {
  if (-not $p) { return $null }
  try { return (Resolve-Path $p).Path } catch { return $p }
}

# Lightweight HTTP (works for non-2xx without throwing)
function Invoke-Http([string]$Method, [string]$Url, [hashtable]$Headers, [string]$BodyJson, [int]$TimeoutSec) {
  $params = @{
    Method     = $Method
    Uri        = $Url
    TimeoutSec = $TimeoutSec
    Proxy      = $null  # Force bypass system proxy
  }
  if ($PSVersionTable.PSVersion.Major -lt 7) {
    $params.UseBasicParsing = $true
  }
  if ($Headers) { $params.Headers = $Headers }
  if ($null -ne $BodyJson) {
    $params.Body = $BodyJson
    if (-not ($Headers -and $Headers.ContainsKey("Content-Type"))) {
      $params.ContentType = "application/json"
    }
  }

  try {
    $response = Invoke-WebRequest @params
    $body = $response.Content
    $respHeaders = @{}
    foreach ($k in $response.Headers.Keys) { $respHeaders[$k] = $response.Headers[$k] }
    return [pscustomobject]@{
      status  = [int]$response.StatusCode
      reason  = "OK"
      headers = $respHeaders
      body    = $body
    }
  }
  catch [System.Net.WebException] {
    $errorResponse = $_.Exception.Response
    $status = 0
    $body = ""
    $respHeaders = @{}
    $reason = $_.Exception.Message
    if ($errorResponse) {
      $status = [int]$errorResponse.StatusCode
      $reader = New-Object System.IO.StreamReader($errorResponse.GetResponseStream())
      $body = $reader.ReadToEnd()
      $reader.Close()
      foreach ($k in $errorResponse.Headers.Keys) { $respHeaders[$k] = $errorResponse.Headers[$k] }
    }
    return [pscustomobject]@{
      status  = $status
      reason  = $reason
      headers = $respHeaders
      body    = $body
    }
  }
  catch {
    return [pscustomobject]@{
      status  = 0
      reason  = $_.Exception.Message
      headers = @{}
      body    = ""
    }
  }
}

function Convert-JsonSafely([string]$s) {
  try { return $s | ConvertFrom-Json -Depth 50 } catch { return $null }
}

function Assert-Envelope($obj, [string]$Where) {
  if (-not $obj) { return $false }
  $ok = $true
  foreach ($k in @("request_id", "data", "error")) {
    if (-not ($obj.PSObject.Properties.Name -contains $k)) {
      Write-Warn "Envelope missing '$k' at $Where"
      $ok = $false
    }
  }
  return $ok
}

function Test-EmptyObject($x) {
  if ($null -eq $x) { return $false }
  if ($x -is [hashtable]) { return ($x.Count -eq 0) }
  if ($x -is [System.Collections.IDictionary]) { return ($x.Count -eq 0) }
  $props = $x.PSObject.Properties
  if ($props) { return (@($props).Count -eq 0) }
  return $false
}

function Get-HeaderValue([hashtable]$Headers, [string]$Name) {
  if (-not $Headers) { return $null }
  $want = $Name.ToLowerInvariant()
  foreach ($k in $Headers.Keys) {
    if ($k -and $k.ToString().ToLowerInvariant() -eq $want) { return $Headers[$k] }
  }
  return $null
}

function Assert-EnvelopeStrict($obj, [string]$Where, [int]$HttpStatus, [hashtable]$Headers, [string]$SentRequestId) {
  if (-not (Assert-Envelope $obj $Where)) { return $false }
  $ok = $true

  $rid = ($obj.request_id -as [string])
  if (-not $rid -or $rid.Trim() -eq "") {
    Write-Warn "Envelope request_id empty at $Where"
    $ok = $false
  }

  if ($SentRequestId) {
    $echo = Get-HeaderValue $Headers "X-Request-Id"
    if (-not $echo -or $echo -ne $SentRequestId) {
      Write-Warn "Missing/invalid X-Request-Id echo at $Where (sent=$SentRequestId, got=$echo)"
      $ok = $false
    }
  }

  if ($HttpStatus -ge 200 -and $HttpStatus -lt 300) {
    if (-not (Test-EmptyObject $obj.error)) {
      Write-Warn "Success must have empty error {} at $Where"
      $ok = $false
    }
  }
  elseif ($HttpStatus -ge 400) {
    if (-not (Test-EmptyObject $obj.data)) {
      Write-Warn "Error must have empty data {} at $Where"
      $ok = $false
    }
    if (-not $obj.error -or -not $obj.error.code) {
      Write-Warn "Error response missing error.code at $Where"
      $ok = $false
    }
  }

  return $ok
}

function Write-CaseResult([string]$TestId, [string]$Status, [string]$Note) {
  $global:CaseResults += [pscustomobject]@{ test_id = $TestId; status = $Status; note = $Note }
}

# ---------- Output directory ----------
if (-not $OutDir -or $OutDir.Trim() -eq "") {
  $defaultOut = Join-Path $RepoRoot ("out\" + (NowStamp))
  $OutDir = $defaultOut
}
New-DirectoryIfMissing $OutDir
New-DirectoryIfMissing (Join-Path $OutDir "responses")
New-DirectoryIfMissing (Join-Path $OutDir "logs")
New-DirectoryIfMissing (Join-Path $OutDir "summaries")
New-DirectoryIfMissing (Join-Path $OutDir "fs")
New-DirectoryIfMissing (Join-Path $OutDir "db")
New-DirectoryIfMissing (Join-Path $OutDir "tmp")

$global:CaseResults = @()
$overallOk = $true
$runnerOk = $false

# ---------- Preflight ----------
Write-Step "Preflight: validate inputs & capture environment"
if (-not $BaseUrl -or $BaseUrl.Trim() -eq "") { Fail "BaseUrl is required." 2 }
if (-not $UmkRoot -or $UmkRoot.Trim() -eq "") { Fail "UmkRoot is required (or set UMK_ROOT)." 2 }

$UmkRootAbs = Get-Abs $UmkRoot
New-DirectoryIfMissing $UmkRootAbs

$envSnap = [pscustomobject]@{
  ts               = (Get-Date).ToString("o")
  base_url         = $BaseUrl
  umk_root         = $UmkRootAbs
  repo_root        = (Get-Abs $RepoRoot)
  powershell       = $PSVersionTable.PSVersion.ToString()
  os               = [Environment]::OSVersion.VersionString
  pid              = $PID
  continue_on_fail = [bool]$ContinueOnFail
  strict           = [bool]$Strict
  include_contract = [bool]$IncludeContract
  include_boundary = [bool]$IncludeBoundary
  include_load     = [bool]$IncludeLoad
  concurrency      = $Concurrency
  load_seconds     = $LoadSeconds
  soak_minutes     = $SoakMinutes
}
Save-Json (Join-Path $OutDir "env.json") $envSnap

# Export env vars for child processes
$env:UMK_BASE_URL = $BaseUrl
$env:UMK_ROOT = $UmkRootAbs
$env:UMK_TIMEOUT_SEC = "$TimeoutSec"
$env:UMK_WAIT_SEC = "$WaitSec"

# ---------- Readiness: health ----------
Write-Step "Readiness: wait for /v1/health"
$healthUrl = ($BaseUrl.TrimEnd("/") + "/v1/health")
$healthOk = $false

$pythonExe = $env:UMK_PYTHON
if (-not $pythonExe) { $pythonExe = "python" }
$healthScript = (Join-Path $RepoRoot "scripts\check-health.py")
if (Test-Path $healthScript) {
  $healthArgs = @($healthScript, "--base-url", $BaseUrl, "--wait-sec", "$WaitSec", "--timeout-sec", "$HttpTimeoutSec")
  try {
    & $pythonExe @healthArgs | Out-Null
    $healthOk = $true
  }
  catch {
    Write-Warn "Health check exception: $($_.Exception.Message)"
  }
}
else {
  Write-Warn "Health script not found: $healthScript. Falling back to direct polling: $healthUrl"
  $deadline = (Get-Date).AddSeconds([Math]::Max(1, $WaitSec))
  while ((Get-Date) -lt $deadline) {
    $r = Invoke-Http "GET" $healthUrl @{} $null $HttpTimeoutSec
    if ($r.status -ge 200 -and $r.status -lt 300) { $healthOk = $true; break }
    Start-Sleep -Seconds 1
  }
}
if (-not $healthOk) {
  Write-CaseResult "PRE-HEALTH" "FAIL" "Service not ready at $healthUrl"
  $overallOk = $false
  if (-not $ContinueOnFail) { Fail "Service not ready: /v1/health failed within WaitSec." 2 }
}
else {
  Write-CaseResult "PRE-HEALTH" "PASS" "Service ready"
}

# ---------- Capabilities snapshot ----------
Write-Step "Snapshot: /v1/capabilities"
$capsUrl = ($BaseUrl.TrimEnd("/") + "/v1/capabilities")
try {
  $capsReqId = ("meta_caps_" + (NowStamp))
  $capsHdr = @{ "X-Request-Id" = $capsReqId }
  $r = Invoke-Http "GET" $capsUrl $capsHdr $null $HttpTimeoutSec
  $j = Convert-JsonSafely $r.body
  Save-Text (Join-Path $OutDir "responses\capabilities.raw.json") $r.body
  Save-Json (Join-Path $OutDir "responses\capabilities.headers.json") $r.headers
  if ($r.status -ge 200 -and $r.status -lt 300 -and (Assert-EnvelopeStrict $j "/v1/capabilities" $r.status $r.headers $capsReqId)) {
    Save-Json (Join-Path $OutDir "responses\capabilities.json") $j
    $features = $j.data.features
    if ($null -eq $features) {
      Write-Warn "capabilities.data.features missing (expected nested features object)."
      Write-CaseResult "META-CAPS-SHAPE" "FAIL" "Missing data.features"
      $overallOk = $false
    }
    else {
      Write-CaseResult "META-CAPS-SHAPE" "PASS" "features present"
    }
    $global:Capabilities = $j
  }
  else {
    $note = if ($r.status -eq 0) { $r.reason } else { "HTTP $($r.status)" }
    Write-CaseResult "META-CAPS" "FAIL" $note
    $overallOk = $false
  }
}
catch {
  Write-CaseResult "META-CAPS" "FAIL" "Exception: $($_.Exception.Message)"
  $overallOk = $false
}

# ---------- Metrics snapshot ----------
Write-Step "Snapshot: /v1/metrics"
$metricsUrl = ($BaseUrl.TrimEnd("/") + "/v1/metrics")
try {
  $metricsReqId = ("meta_metrics_" + (NowStamp))
  $metricsHdr = @{ "X-Request-Id" = $metricsReqId }
  $r = Invoke-Http "GET" $metricsUrl $metricsHdr $null $HttpTimeoutSec
  Save-Text (Join-Path $OutDir "responses\metrics.raw.json") $r.body
  Save-Json (Join-Path $OutDir "responses\metrics.headers.json") $r.headers
  $j = Convert-JsonSafely $r.body
  if ($r.status -ge 200 -and $r.status -lt 300 -and (Assert-EnvelopeStrict $j "/v1/metrics" $r.status $r.headers $metricsReqId)) {
    Write-CaseResult "META-METRICS" "PASS" "HTTP $($r.status)"
  }
  else {
    $note = if ($r.status -eq 0) { $r.reason } else { "HTTP $($r.status)" }
    Write-CaseResult "META-METRICS" "FAIL" $note
    $overallOk = $false
  }
}
catch {
  Write-CaseResult "META-METRICS" "FAIL" "Exception: $($_.Exception.Message)"
  $overallOk = $false
}

# ---------- Strict python gate runner (P0 E2E) ----------
function Find-Runner([string]$RepoRoot, [string]$Override) {
  if ($Override -and (Test-Path $Override)) { return (Get-Abs $Override) }
  $candidates = @(
    (Join-Path $RepoRoot "scripts\gate\runners\umk_gate_runner_strict.py"),
    (Join-Path $RepoRoot "scripts\gate\runner\umk_gate_runner_strict.py"),
    (Join-Path $RepoRoot "scripts\gate\umk_gate_runner_strict.py"),
    (Join-Path $RepoRoot "umk_gate_runner_strict.py")
  )
  foreach ($p in $candidates) { if (Test-Path $p) { return (Get-Abs $p) } }
  return $null
}

if (-not $SkipStrictRunner) {
  Write-Step "Strict Gate Runner (python): discover and execute"
  $runner = Find-Runner $RepoRoot $RunnerPath
  if (-not $runner) {
    $msg = "Strict runner not found. Provide -RunnerPath or place it under scripts\gate\runners\umk_gate_runner_strict.py."
    if ($AllowRunnerMissing) {
      Write-Warn $msg
      Write-CaseResult "RUNNER-DISCOVERY" "SKIP" $msg
    }
    else {
      Write-CaseResult "RUNNER-DISCOVERY" "FAIL" $msg
      $overallOk = $false
    }
  }
  else {
    Write-Info "Runner: $runner"
    $stdoutPath = Join-Path $OutDir "logs\gate_runner.stdout.txt"
    $stderrPath = Join-Path $OutDir "logs\gate_runner.stderr.txt"

    $cmdArgs = @($runner, "--base-url", $BaseUrl, "--umk-root", $UmkRootAbs, "--out-dir", $OutDir) + $RunnerArgs
    Write-Info ("Exec: " + $PythonExe + " " + ($cmdArgs -join " "))
    try {
      $p = Start-Process -FilePath $PythonExe -ArgumentList $cmdArgs -NoNewWindow -PassThru -Wait `
        -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath
      $rc = $p.ExitCode
      if ($rc -ne 0) {
        Write-CaseResult "RUNNER-STRICT" "FAIL" "ExitCode=$rc (see logs)"
        $overallOk = $false
      }
      else {
        Write-CaseResult "RUNNER-STRICT" "PASS" "ExitCode=0"
        $runnerOk = $true
      }
    }
    catch {
      Write-CaseResult "RUNNER-STRICT" "FAIL" "Exception: $($_.Exception.Message)"
      $overallOk = $false
    }
  }
}
else {
  Write-CaseResult "RUNNER-STRICT" "SKIP" "Skipped by -SkipStrictRunner"
}

# ---------- Contract probes (OpenAPI-derived where possible) ----------
function Get-OpenApi() {
  $candidates = @(
    ($BaseUrl.TrimEnd("/") + "/openapi.json"),
    ($BaseUrl.TrimEnd("/") + "/v1/openapi.json"),
    ($BaseUrl.TrimEnd("/") + "/openapi.yaml"),
    ($BaseUrl.TrimEnd("/") + "/v1/openapi.yaml")
  )
  foreach ($u in $candidates) {
    try {
      $r = Invoke-Http "GET" $u @{} $null $HttpTimeoutSec
      if ($r.status -ge 200 -and $r.status -lt 300 -and $r.body) {
        return [pscustomobject]@{ url = $u; body = $r.body; status = $r.status }
      }
    }
    catch { }
  }
  return $null
}

$openapi = $null
if ($IncludeContract -or $IncludeBoundary -or $IncludeLoad) {
  Write-Step "Discover OpenAPI for probes"
  $openapi = Get-OpenApi
  if ($openapi) {
    Save-Text (Join-Path $OutDir "responses\openapi.raw") $openapi.body
    Write-CaseResult "OPENAPI-DISCOVERY" "PASS" $openapi.url
  }
  else {
    Write-CaseResult "OPENAPI-DISCOVERY" "SKIP" "OpenAPI not exposed by service; probes skipped"
  }
}

if (-not $openapi) {
  if ($IncludeContract) { Write-CaseResult "CONTRACT-PROBES" "SKIP" "OpenAPI not available; contract probes skipped" }
  if ($IncludeBoundary) { Write-CaseResult "BOUNDARY-PROBES" "SKIP" "OpenAPI not available; boundary probes skipped" }
  if ($IncludeLoad) { Write-CaseResult "LOAD-SUITE" "SKIP" "OpenAPI not available; load/soak skipped" }
}

function Convert-OpenApiJson([string]$raw) {
  try { return ($raw | ConvertFrom-Json -Depth 200) } catch { return $null }
}

$openapiObj = $null
if ($openapi) {
  $openapiObj = Convert-OpenApiJson $openapi.body
}

function Test-OpMethod($ops, [string]$method) {
  if (-not $ops) { return $false }
  return (@($ops.PSObject.Properties.Match($method))).Count -gt 0
}

function Get-OpProperty($ops, [string]$name) {
  if (-not $ops) { return $null }
  $match = $ops.PSObject.Properties.Match($name)
  if (@($match).Count -gt 0) {
    return $match[0].Value
  }
  return $null
}

function Get-SafeGetEndpoints($oa) {
  $safe = @()
  if (-not $oa -or -not $oa.paths) { return $safe }
  foreach ($p in $oa.paths.PSObject.Properties) {
    $path = $p.Name
    $ops = $p.Value
    if (Test-OpMethod $ops "get") {
      if ($path -match "^/docs" -or $path -match "^/redoc") { continue }
      if ($path -match "\{") { continue }

      $getOp = Get-OpProperty $ops "get"
      if (-not $getOp) { continue }
      $params = Get-OpProperty $getOp "parameters"
      if (-not $params) {
        $params = Get-OpProperty $ops "parameters"
      }
      $skip = $false
      if ($params) {
        foreach ($param in $params) {
          $pIn = ($param.in -as [string])
          if ($pIn -eq "path") { $skip = $true; break }
          if ($pIn -eq "query" -and $param.required) { $skip = $true; break }
        }
      }
      if ($skip) { continue }
      $safe += $path
    }
  }
  return $safe | Sort-Object -Unique
}

function Invoke-EnvelopeGetProbe([string]$Path, [string]$TestId) {
  $u = $BaseUrl.TrimEnd("/") + $Path
  $sentReqId = ("probe_" + $TestId)
  $hdr = @{ "X-Request-Id" = $sentReqId }
  $r = Invoke-Http "GET" $u $hdr $null $HttpTimeoutSec
  $j = Convert-JsonSafely $r.body
  Save-Text (Join-Path $OutDir ("responses\probe_" + $TestId + ".raw.json")) $r.body
  Save-Json  (Join-Path $OutDir ("responses\probe_" + $TestId + ".headers.json")) $r.headers
  $ok = ($r.status -ge 200 -and $r.status -lt 300 -and (Assert-EnvelopeStrict $j $Path $r.status $r.headers $sentReqId))
  if ($ok) { Write-CaseResult $TestId "PASS" "GET $Path" } else { Write-CaseResult $TestId "FAIL" "GET $Path HTTP $($r.status)"; $script:overallOk = $false }
}

if ($IncludeContract -and $openapiObj) {
  Write-Step "Contract probes: envelope on safe GET endpoints (sampled)"
  $safeGets = Get-SafeGetEndpoints $openapiObj
  $must = @("/v1/health", "/v1/capabilities", "/v1/metrics")
  foreach ($p in $must) { if ($safeGets -notcontains $p) { $safeGets += $p } }
  $safeGets = $safeGets | Sort-Object -Unique

  $sample = $safeGets | Select-Object -First 20
  $i = 0
  foreach ($p in $sample) {
    $i++
    Invoke-EnvelopeGetProbe $p ("CONTRACT-GET-" + "{0:D2}" -f $i)
  }
}

# ---------- Boundary probes ----------
function Get-AllEndpoints($oa) {
  $eps = @()
  if (-not $oa -or -not $oa.paths) { return $eps }
  foreach ($p in $oa.paths.PSObject.Properties) {
    $path = $p.Name
    $ops = $p.Value
    foreach ($m in @("get", "post", "put", "patch", "delete")) {
      if (Test-OpMethod $ops $m) { $eps += [pscustomobject]@{ method = $m.ToUpper(); path = $path } }
    }
  }
  return $eps
}

function Invoke-BoundaryProbe($ep, [string]$TestId) {
  $u = $BaseUrl.TrimEnd("/") + $ep.path
  $sentReqId = ("b_" + $TestId)
  $hdr = @{ "X-Request-Id" = $sentReqId; "Content-Type" = "application/json" }

  $body = $null
  if ($ep.method -in @("POST", "PUT", "PATCH")) { $body = "{}" }

  $url2 = $u
  $url2 = [Regex]::Replace($url2, "\{[^}]+\}", "00000000-0000-0000-0000-000000000000")
  if ($ep.method -eq "GET" -and $url2 -notmatch "\?") { $url2 = $url2 + "?__probe=1" }

  $r = Invoke-Http $ep.method $url2 $hdr $body $HttpTimeoutSec
  $j = Convert-JsonSafely $r.body

  Save-Text (Join-Path $OutDir ("responses\boundary_" + $TestId + ".raw.json")) $r.body
  Save-Json  (Join-Path $OutDir ("responses\boundary_" + $TestId + ".meta.json")) ([pscustomobject]@{method = $ep.method; path = $ep.path; url = $url2; status = $r.status; reason = $r.reason })
  Save-Json  (Join-Path $OutDir ("responses\boundary_" + $TestId + ".headers.json")) $r.headers

  $envOk = $false
  if ($j) { $envOk = Assert-EnvelopeStrict $j ($ep.method + " " + $ep.path) $r.status $r.headers $sentReqId }
  if ($envOk) {
    Write-CaseResult $TestId "PASS" ("Envelope OK (" + $ep.method + " " + $ep.path + ") HTTP " + $r.status)
  }
  else {
    Write-CaseResult $TestId "FAIL" ("Envelope missing/invalid (" + $ep.method + " " + $ep.path + ") HTTP " + $r.status)
    $script:overallOk = $false
  }
}

if ($IncludeBoundary -and $openapiObj) {
  Write-Step "Boundary probes: envelope+error shape with minimal invalid requests (sampled)"
  $eps = Get-AllEndpoints $openapiObj | Where-Object { $_.path -match "^/v[12]/" }
  $sample = $eps | Select-Object -First 40
  $i = 0
  foreach ($ep in $sample) {
    $i++
    Invoke-BoundaryProbe $ep ("BOUNDARY-" + "{0:D2}" -f $i)
    if (-not $ContinueOnFail -and -not $overallOk) { break }
  }
}

# ---------- Load / Soak ----------
function Invoke-LoadTest([string[]]$Paths, [string]$TestId, [int]$Seconds, [int]$Concurrency) {
  if (-not $Paths -or $Paths.Count -eq 0) { Write-CaseResult $TestId "SKIP" "No safe GET endpoints"; return }
  $endAt = (Get-Date).AddSeconds([Math]::Max(1, $Seconds))
  $lat = New-Object System.Collections.Generic.List[double]
  $errs = 0
  $reqs = 0

  $scriptBlock = {
    param($BaseUrl, $Path, $HttpTimeoutSec)
    $u = $BaseUrl.TrimEnd("/") + $Path
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    try {
      $r = Invoke-Http "GET" $u @{} $null $HttpTimeoutSec
      $sw.Stop()
      return [pscustomobject]@{ ok = ($r.status -ge 200 -and $r.status -lt 300); ms = $sw.Elapsed.TotalMilliseconds; status = $r.status }
    }
    catch {
      $sw.Stop()
      return [pscustomobject]@{ ok = $false; ms = $sw.Elapsed.TotalMilliseconds; status = 0 }
    }
  }

  while ((Get-Date) -lt $endAt) {
    $jobs = @()
    for ($i = 0; $i -lt $Concurrency; $i++) {
      $p = $Paths[ $i % $Paths.Count ]
      $jobs += Start-Job -ScriptBlock $scriptBlock -ArgumentList @($BaseUrl, $p, $HttpTimeoutSec)
    }
    $results = Receive-Job -Job $jobs -Wait -AutoRemoveJob
    foreach ($r in $results) {
      $reqs++
      $lat.Add([double]$r.ms)
      if (-not $r.ok) { $errs++ }
    }
  }

  $arr = $lat.ToArray() | Sort-Object
  $p50 = if ($arr.Length -gt 0) { $arr[[int]([Math]::Floor($arr.Length * 0.50))] } else { 0 }
  $p95 = if ($arr.Length -gt 0) { $arr[[int]([Math]::Floor($arr.Length * 0.95))] } else { 0 }
  $p99 = if ($arr.Length -gt 0) { $arr[[int]([Math]::Floor($arr.Length * 0.99))] } else { 0 }

  $summary = [pscustomobject]@{
    test_id      = $TestId
    duration_sec = $Seconds
    concurrency  = $Concurrency
    requests     = $reqs
    errors       = $errs
    error_rate   = if ($reqs -gt 0) { [Math]::Round($errs / $reqs, 4) } else { 0 }
    p50_ms       = [Math]::Round($p50, 2)
    p95_ms       = [Math]::Round($p95, 2)
    p99_ms       = [Math]::Round($p99, 2)
  }

  Save-Json (Join-Path $OutDir ("summaries\" + $TestId.ToLower() + ".json")) $summary

  if ($summary.error_rate -le 0.01) {
    Write-CaseResult $TestId "PASS" ("error_rate=" + $summary.error_rate)
  }
  else {
    Write-CaseResult $TestId "FAIL" ("error_rate=" + $summary.error_rate)
    $script:overallOk = $false
  }
}

if ($IncludeLoad -and $openapiObj) {
  Write-Step "Load test: safe GET endpoints"
  $safeGets = (Get-SafeGetEndpoints $openapiObj) | Where-Object { $_ -match "^/v1/" }
  foreach ($p in @("/v1/health", "/v1/capabilities", "/v1/metrics")) { if ($safeGets -notcontains $p) { $safeGets += $p } }
  $safeGets = $safeGets | Sort-Object -Unique

  Invoke-LoadTest ($safeGets | Select-Object -First 5) "LOAD-READ-001" $LoadSeconds $Concurrency
  if ($SoakMinutes -gt 0) { Invoke-LoadTest ($safeGets | Select-Object -First 5) "SOAK-READ-001" ($SoakMinutes * 60) $Concurrency }
}

# ---------- Reports ----------
Write-Step "Write final reports"
$report = [pscustomobject]@{
  ts                   = (Get-Date).ToString("o")
  base_url             = $BaseUrl
  umk_root             = $UmkRootAbs
  out_dir              = (Get-Abs $OutDir)
  strict_runner_passed = [bool]$runnerOk
  overall_passed       = [bool]$overallOk
  results              = $global:CaseResults
}
Save-Json (Join-Path $OutDir "gate_report.json") $report

Write-Host ""
Write-Host "==================== SUMMARY ====================" -ForegroundColor White
Write-Host ("OutDir: " + (Get-Abs $OutDir))
Write-Host ("Overall: " + $(if ($overallOk) { "PASS" } else { "FAIL" })) -ForegroundColor $(if ($overallOk) { "Green" } else { "Red" })
Write-Host ("Strict Runner: " + $(if ($runnerOk) { "PASS" } else { if ($SkipStrictRunner) { "SKIP" } else { "FAIL" } }))
Write-Host "gate_report.json: $(Join-Path $OutDir 'gate_report.json')"
Write-Host "env.json:         $(Join-Path $OutDir 'env.json')"

if ($overallOk) { exit 0 } else { exit 1 }
