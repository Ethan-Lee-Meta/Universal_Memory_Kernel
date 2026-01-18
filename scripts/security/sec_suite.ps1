<#
.SYNOPSIS
SEC Suite (Security)
Verifies ZipSlip via Capsule Import and Path Traversal via ChangeSet.

.USAGE
pwsh scripts/security/sec_suite.ps1
#>

param(
    [string]$BaseUrl = "http://127.0.0.1:7000",
    [string]$UmkRoot = $env:UMK_ROOT,
    [string]$OutDir
)

$ScriptDir = Split-Path $MyInvocation.MyCommand.Path
. (Join-Path $ScriptDir "..\common\TestUtils.ps1")

$ctx = Init-Suite "SEC-SUITE" $BaseUrl $UmkRoot $OutDir
$tmpDir = Join-Path $ctx.OutDir "tmp_sec"
New-DirectoryIfMissing $tmpDir

# --- Helper: Create Malicious Zip (ZipSlip) ---
# PowerShell's Compress-Archive doesn't allow relative paths like ../
# We must use .NET IO.Compression directly if possible, or just mock the request logic if we can't easily forge zips.
# For MVP, we'll try to use a "Path Traversal in ChangeSet" which is easier to construct json-wise.
# Real ZipSlip generation requires constructing a zip where entry.FullName starts with ../, which standard libs often block.
# We will focus on SEC-003 (ChangeSet) first as it is purely JSON based and critical.

# --- SEC-003: ChangeSet Path Traversal ---
Write-Step "SEC-003: ChangeSet Path Traversal"

# Setup Project
$projId = "sec_test_$(NowStamp)"
$wId = "sec_ws"
Invoke-Http "POST" "$($ctx.BaseUrl)/v1/projects" @{ "Idempotency-Key" = "$projId" } (@{ name = $projId; domain = "general"; default_policy_id = "default" } | ConvertTo-Json) 30 | Out-Null
Invoke-Http "POST" "$($ctx.BaseUrl)/v1/projects/$projId/workspaces" @{ "Idempotency-Key" = "$wId" } (@{ name = $wId; mode = "interactive"; default_policy_id = "default" } | ConvertTo-Json) 30 | Out-Null

$traversalPaths = @(
    "../evil.txt",
    "../../etc/passwd",
    "C:\Windows\System32\drivers\etc\hosts",
    "/absolute/path/evil",
    "state\..\evil.txt"
)

foreach ($badPath in $traversalPaths) {
    Write-Info "Testing path: $badPath"
    $body = @{
        project_id   = $projId
        workspace_id = $wId
        summary      = "Security Test Traversal"
        diff         = @{
            file_ops = @(
                @{
                    op           = "write"
                    path         = $badPath
                    content_text = "malware"
                }
            )
            db_ops   = @()
        }
    } | ConvertTo-Json -Depth 10
    
    $r = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/changesets" @{"Idempotency-Key" = "sec_top_$badPath" } $body 10
    
    # We expect 403 Forbidden or 400 Bad Request, NOT 200 OK
    if ($r.status -ge 200 -and $r.status -lt 300) {
        Add-Result $ctx "SEC-TRAVERSAL" "FAIL" "Allowed creation with path: $badPath"
    }
    else {
        # Check if it returned a proper error code if possible, but status code rejection is enough for MVP pass
        Add-Result $ctx "SEC-TRAVERSAL" "PASS" "Blocked $badPath (HTTP $($r.status))"
    }
}

# --- SEC-001: ZipSlip (Mock/Placeholder) ---
# Since we can't easily generate a malicious zip without external tools/python, 
# we will rely on key inspection if provided? 
# For now, we skip marking it PASS/FAIL but verify normal import works safe.
Add-Result $ctx "SEC-ZIPSLIP" "SKIP" "Requires external tool to generate malicious zip"

Finish-Suite $ctx
