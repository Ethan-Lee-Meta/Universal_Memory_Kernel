<#
.SYNOPSIS
Shared utilities for UMK Test Suites (PERF, SEC, COMPAT, OBS, FI).
Contains: Logging, HTTP Client (Polyfill), Envelope Assertions, File Helpers.

.USAGE
. "$PSScriptRoot\..\common\TestUtils.ps1"
#>

# --- Global Environment & Defaults ---
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

# Fix proxy for localhost
$Env:HTTP_PROXY = ""
$Env:HTTPS_PROXY = ""
$Env:ALL_PROXY = ""
$Env:NO_PROXY = "*"

# --- Logging & Output ---
function NowStamp() { return (Get-Date).ToString("yyyyMMdd_HHmmss") }

function Write-Step([string]$Msg) { Write-Host ("[STEP] " + $Msg) -ForegroundColor Cyan }
function Write-Info([string]$Msg) { Write-Host ("[INFO] " + $Msg) -ForegroundColor Gray }
function Write-Warn([string]$Msg) { Write-Host ("[WARN] " + $Msg) -ForegroundColor Yellow }
function Write-Fail([string]$Msg) { Write-Host ("[FAIL] " + $Msg) -ForegroundColor Red }
function Write-Pass([string]$Msg) { Write-Host ("[PASS] " + $Msg) -ForegroundColor Green }

function Fail([string]$Msg, [int]$Code = 1) {
    Write-Fail $Msg
    exit $Code
}

# --- File System ---
function New-DirectoryIfMissing([string]$Path) {
    if (-not $Path -or $Path.Trim() -eq "") { return }
    if (-not (Test-Path $Path)) { New-Item -ItemType Directory -Force -Path $Path | Out-Null }
}

function Get-Abs([string]$p) {
    if (-not $p) { return $null }
    try { return (Resolve-Path $p).Path } catch { return $p }
}

$Script:RepoRoot = Get-Abs (Join-Path $PSScriptRoot "..\..")

function Get-RelPath([string]$p) {
    if (-not $p) { return $p }
    $abs = Get-Abs $p
    if (-not $abs -or -not $Script:RepoRoot) { return $p }
    try {
        $root = $Script:RepoRoot.TrimEnd("\", "/")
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

function Save-Text([string]$Path, [string]$Text) {
    New-DirectoryIfMissing (Split-Path -Parent $Path)
    [IO.File]::WriteAllText($Path, $Text, [Text.Encoding]::UTF8)
}

function Save-Json([string]$Path, $Obj) {
    New-DirectoryIfMissing (Split-Path -Parent $Path)
    $json = $Obj | ConvertTo-Json -Depth 50 -Compress
    [IO.File]::WriteAllText($Path, $json, [Text.Encoding]::UTF8)
}

function Convert-JsonSafely([string]$s) {
    try { return $s | ConvertFrom-Json -Depth 50 } catch { return $null }
}

# --- HTTP Client (PowerShell Core + Windows Compat) ---
function Invoke-Http([string]$Method, [string]$Url, [hashtable]$Headers, [string]$BodyJson, [int]$TimeoutSec) {
    $params = @{
        Method     = $Method
        Uri        = $Url
        TimeoutSec = $TimeoutSec
        Proxy      = $null
    }
    if ($PSVersionTable.PSVersion.Major -lt 7) {
        $params.UseBasicParsing = $true
    }
    else {
        # PowerShell Core 7+ supports skipping error check for 4xx/5xx
        $params.SkipHttpErrorCheck = $true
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
        # FIX: Use .Keys for compatibility with PS 7+ and Desktop 5.1
        foreach ($k in $response.Headers.Keys) { $respHeaders[$k] = $response.Headers[$k] }
        
        return [pscustomobject]@{
            status  = [int]$response.StatusCode
            reason  = "OK"
            headers = $respHeaders
            body    = $body
            ts      = (Get-Date)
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
            ts      = (Get-Date)
        }
    }
    catch {
        return [pscustomobject]@{
            status  = 0
            reason  = $_.Exception.Message
            headers = @{}
            body    = ""
            ts      = (Get-Date)
        }
    }
}

# --- Assertion Helpers ---
function Test-EmptyObject($x) {
    if ($null -eq $x) { return $false }
    if ($x -is [hashtable]) { return ($x.Count -eq 0) }
    if ($x -is [System.Collections.IDictionary]) { return ($x.Count -eq 0) }
    $props = $x.PSObject.Properties
    if ($props) { return (@($props).Count -eq 0) } # FIX: Cast to array for PS strict mode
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
    if (-not $obj) { Write-Warn "Response is null/empty at $Where"; return $false }
    
    $ok = $true
    # 1. Top-level keys
    foreach ($k in @("request_id", "data", "error")) {
        if (-not ($obj.PSObject.Properties.Name -contains $k)) {
            Write-Warn "Envelope missing '$k' at $Where"
            $ok = $false
        }
    }
    
    # 2. Request ID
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

    # 3. Data/Error exclusivity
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
        if (-not $obj.error.code) {
            Write-Warn "Error response missing error.code at $Where"
            $ok = $false
        }
    }

    return $ok
}

# --- Suite Initialization ---
function Init-Suite([string]$SuiteName, [string]$BaseUrl, [string]$UmkRoot, [string]$OutDir) {
    if (-not $BaseUrl) { Fail "BaseUrl required" }
    if (-not $UmkRoot) { Fail "UmkRoot required" }
    
    $timestamp = NowStamp
    if (-not $OutDir) {
        $OutDir = Join-Path $UmkRoot "out\$timestamp"
    }
    $outDirAbs = Get-Abs $OutDir
    New-DirectoryIfMissing $outDirAbs
    New-DirectoryIfMissing (Join-Path $outDirAbs "responses")
    New-DirectoryIfMissing (Join-Path $outDirAbs "logs")
    New-DirectoryIfMissing (Join-Path $outDirAbs "summaries")
    
    Write-Host "=== SUITE: $SuiteName ===" -ForegroundColor Cyan
    Write-Info "BaseUrl: $BaseUrl"
    Write-Info "OutDir:  $(Get-RelPath $outDirAbs)"
    
    return [pscustomobject]@{
        Name    = $SuiteName
        OutDir  = $outDirAbs
        OutDirRel = Get-RelPath $outDirAbs
        BaseUrl = $BaseUrl.TrimEnd("/")
        Context = @{ Results = @() }
    }
}

function Add-Result($SuiteCtx, [string]$TestId, [string]$Status, [string]$Note) {
    $r = [pscustomobject]@{ test_id = $TestId; status = $Status; note = $Note }
    $SuiteCtx.Context.Results += $r
    
    $color = if ($Status -eq "PASS") { "Green" } elseif ($Status -eq "SKIP") { "Yellow" } else { "Red" }
    Write-Host "[$TestId] $Status - $Note" -ForegroundColor $color
}

function Finish-Suite($SuiteCtx) {
    $report = [pscustomobject]@{
        suite   = $SuiteCtx.Name
        ts      = (Get-Date).ToString("o")
        results = $SuiteCtx.Context.Results
        passed  = -not ($SuiteCtx.Context.Results.status -contains "FAIL")
    }
    
    $path = Join-Path $SuiteCtx.OutDir "summaries\$($SuiteCtx.Name)_report.json"
    Save-Json $path $report
    
    Write-Host ""
    if ($report.passed) {
        Write-Pass "SUITE PASSED"
        exit 0
    }
    else {
        Write-Fail "SUITE FAILED"
        exit 1
    }
}
