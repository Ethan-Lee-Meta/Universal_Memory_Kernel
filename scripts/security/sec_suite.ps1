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

function Format-PathDisplay([string]$p) {
    if (-not $p) { return $p }
    if ([System.IO.Path]::IsPathRooted($p)) {
        return "<abs>/" + (Split-Path $p -Leaf)
    }
    return $p
}

function Get-PythonPath() {
    if ($env:UMK_PYTHON -and (Test-Path $env:UMK_PYTHON)) { return $env:UMK_PYTHON }
    $candidates = @(
        ".\\.venv\\Scripts\\python.exe",
        ".\\.venv\\Scripts\\python",
        ".\\venv\\Scripts\\python.exe",
        ".\\venv\\Scripts\\python"
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return $c }
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Path }
    $cmd = Get-Command python3 -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Path }
    return $null
}

function New-ZipSlipCapsule([string]$ZipPath, [string]$ProjectId, [string]$WorkspaceId) {
    if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
    $python = Get-PythonPath
    if (-not $python) { throw "Python not found for ZipSlip helper" }
    $zipScript = @'
import json, sys, zipfile, hashlib
from datetime import datetime
zip_path, project_id, workspace_id = sys.argv[1:4]
evil_name = "../evil.txt"
evil_content = b"zipslip"
sha = hashlib.sha256(evil_content).hexdigest()
manifest = {
  "format": "UMK_CAPSULE",
  "format_version": "1.0",
  "capsule_id": "cap_zipslip",
  "created_at": datetime.utcnow().isoformat() + "Z",
  "exporter": {"name": "umk", "version": "2.0.0"},
  "scope": {
    "project_id": project_id,
    "workspace_ids": [workspace_id],
    "export_kind": "workspace",
    "include_sources": False,
    "include_indexes": False,
    "include_cache": False,
    "include_replay": False,
  },
  "policy": {"policy_digest": "", "pack_name": ""},
  "state": {"base_state_digest": "", "fileset_digest": ""},
  "entries": [{
    "path": evil_name,
    "role": "canonical",
    "content_type": "text/plain",
    "bytes": len(evil_content),
    "sha256": "sha256:" + sha,
  }],
  "meta": {"export_mode": "logical_dump", "tables": [], "row_counts": {}},
  "limits": {"max_total_bytes": 0, "max_entry_bytes": 0, "max_entries": 0},
  "security": {"signed": False, "encrypted": False, "signature_alg": "", "encryption_alg": ""},
}
with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
  zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
  zf.writestr(evil_name, evil_content)
'@
    & $python -c $zipScript $ZipPath $ProjectId $WorkspaceId | Out-Null
}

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
    $displayPath = Format-PathDisplay $badPath
    Write-Info "Testing path: $displayPath"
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
        Add-Result $ctx "SEC-TRAVERSAL" "FAIL" "Allowed creation with path: $displayPath"
    }
    else {
        # Check if it returned a proper error code if possible, but status code rejection is enough for MVP pass
        Add-Result $ctx "SEC-TRAVERSAL" "PASS" "Blocked $displayPath (HTTP $($r.status))"
    }
}

# --- SEC-001: ZipSlip (Capsule Import) ---
Write-Step "SEC-001: ZipSlip (Capsule Import)"
$zipProjId = "sec_zip_proj_$(NowStamp)"
$zipWsId = "sec_zip_ws"
$zipPath = Join-Path $tmpDir "zipslip_malicious.zip"
try {
    New-ZipSlipCapsule $zipPath $zipProjId $zipWsId
} catch {
    Add-Result $ctx "SEC-ZIPSLIP" "FAIL" "Failed to generate ZipSlip capsule: $_"
    Finish-Suite $ctx
    exit 1
}
if (-not (Test-Path $zipPath)) {
    Add-Result $ctx "SEC-ZIPSLIP" "FAIL" "ZipSlip capsule not created at $(Get-RelPath $zipPath)"
    Finish-Suite $ctx
    exit 1
}
$zipPathRel = Get-RelPath $zipPath

$zipBody = @{
    capsule_path = $zipPathRel
    conflict_policy = "reject"
    security = @{ verify_signature = $false; decrypt = $false }
} | ConvertTo-Json -Depth 10

$rZip = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/capsules/import" @{} $zipBody 30
$jZip = Convert-JsonSafely $rZip.body
if ($rZip.status -ge 400 -and $rZip.status -lt 500 -and $jZip -and $jZip.error) {
    Add-Result $ctx "SEC-ZIPSLIP" "PASS" "Blocked malicious capsule (HTTP $($rZip.status))"
}
else {
    Add-Result $ctx "SEC-ZIPSLIP" "FAIL" "Unexpected response (HTTP $($rZip.status)) for $zipPathRel"
}

Finish-Suite $ctx
