<#
.SYNOPSIS
COMPAT-001 Golden Diff Suite
Snapshot matching for critical DTOs (Capabilities, Metrics).

.USAGE
pwsh scripts/compat/compat_golden.ps1
#>

param(
    [string]$BaseUrl = "http://127.0.0.1:7000",
    [string]$UmkRoot = $env:UMK_ROOT,
    [string]$OutDir,
    [switch]$UpdateGolden
)

$ScriptDir = Split-Path $MyInvocation.MyCommand.Path
. (Join-Path $ScriptDir "..\common\TestUtils.ps1")

$ctx = Init-Suite "COMPAT-GOLDEN" $BaseUrl $UmkRoot $OutDir
$goldenDir = Join-Path $ScriptDir "datas" # Store goldens next to script
New-DirectoryIfMissing $goldenDir

function Assert-JsonMatch([string]$ActualJson, [string]$Id) {
    $goldenFile = Join-Path $goldenDir "$Id.golden.json"
    $actualObj = Convert-JsonSafely $ActualJson
    # Scrub volatile fields
    if ($actualObj.PSObject.Properties.Match('request_id')) { $actualObj.request_id = "<REDACTED>" }
    if ($actualObj.PSObject.Properties.Match('meta')) { $actualObj.meta = $null }
    
    $canonJson = $actualObj | ConvertTo-Json -Depth 50 -Compress # Normalize formatting
    
    if (-not (Test-Path $goldenFile) -or $UpdateGolden) {
        $canonJson | Out-File -FilePath $goldenFile -Encoding utf8
        Add-Result $ctx $Id "SKIP" "Golden file created/updated: $goldenFile"
        return
    }
    
    $expectedJson = Get-Content $goldenFile -Raw -Encoding utf8
    
    # Simple exact match for MVP. 
    # For robust compat, we should do schema check or deep diff ignoring values, 
    # but exact structure match (with consistent serialization) is a good strict start.
    if ($canonJson -eq $expectedJson) {
        Add-Result $ctx $Id "PASS" "Matches golden"
    }
    else {
        # Save diff for debug
        $diffPath = Join-Path $ctx.OutDir "responses\${Id}_diff.json"
        $canonJson | Out-File -FilePath $diffPath -Encoding utf8
        Add-Result $ctx $Id "FAIL" "Mismatch vs golden (See $diffPath)"
    }
}

# --- 1. Capabilities (Strict Locked Shape) ---
Write-Step "Checking /v1/capabilities..."
$r = Invoke-Http "GET" "$($ctx.BaseUrl)/v1/capabilities" @{} $null 10
if ($r.status -eq 200) {
    # Check required fields (OpenAPI v2 alignment)
    $obj = Convert-JsonSafely $r.body
    
    # Spot check a few known keys from the Addendum patch
    $hasFeatures = $obj.data.features -ne $null
    $hasGraphObj = $obj.data.features.graph -is [System.Collections.IDictionary] -or $obj.data.features.graph -is [hashtable] -or $obj.data.features.graph -is [System.Management.Automation.PSCustomObject]
    
    if ($hasFeatures -and $hasGraphObj) {
        Add-Result $ctx "COMPAT-CAPS-SHAPE" "PASS" "Features.graph is object (OpenAPI v2 compliant)"
    }
    else {
        Add-Result $ctx "COMPAT-CAPS-SHAPE" "FAIL" "Features.graph is missing or not object"
    }
    
    # Golden check (ignoring specific version string if we scrub it? No, keeping strict for now)
    # We might need to scrub version/ts
    Assert-JsonMatch $r.body "capabilities"
}
else {
    Add-Result $ctx "COMPAT-CAPS" "FAIL" "HTTP $($r.status)"
}

# --- 2. Metrics (Schema Check) ---
Write-Step "Checking /v1/metrics..."
$r = Invoke-Http "GET" "$($ctx.BaseUrl)/v1/metrics" @{} $null 10
if ($r.status -eq 200) {
    Assert-JsonMatch $r.body "metrics"
}
else {
    Add-Result $ctx "COMPAT-METRICS" "FAIL" "HTTP $($r.status)"
}

Finish-Suite $ctx
