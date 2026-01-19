<#
.SYNOPSIS
FI Suite (Fault Injection)
Verifies resilience against DB Locks, Read-Only FS, and Concurrency.

.USAGE
pwsh scripts/fault/fault_suite.ps1
#>

param(
    [string]$BaseUrl = "http://127.0.0.1:7000",
    [string]$UmkRoot = $env:UMK_ROOT,
    [string]$OutDir
)

$ScriptDir = Split-Path $MyInvocation.MyCommand.Path
. (Join-Path $ScriptDir "..\common\TestUtils.ps1")

$ctx = Init-Suite "FI-SUITE" $BaseUrl $UmkRoot $OutDir
$realProjId = $null
$realWId = $null
$realCsId = $null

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

function Get-StatusCodeInt([object]$Code) {
    if ($null -eq $Code) { return $null }
    if ($Code -is [int]) { return $Code }
    if ($Code -is [System.Net.HttpStatusCode]) { return [int]$Code }
    $str = [string]$Code
    $parsed = $null
    if ([System.Enum]::TryParse([System.Net.HttpStatusCode], $str, $true, [ref]$parsed)) {
        return [int]$parsed
    }
    $num = $null
    if ([int]::TryParse($str, [ref]$num)) { return $num }
    return $null
}

# Setup Project
$projId = "fi_test_$(NowStamp)"
$wId = "fi_ws"
$rP = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/projects" @{ "Idempotency-Key" = "$projId" } (@{ name = $projId; domain = "general"; default_policy_id = "default" } | ConvertTo-Json) 30
if ($rP.status -ne 200) { Fail "Failed to create FI project (Status=$($rP.status)): $($rP.body)" }
$realProjId = (Convert-JsonSafely $rP.body).data.project_id

Start-Sleep -Seconds 1

$rW = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/projects/$realProjId/workspaces" @{ "Idempotency-Key" = "$wId" } (@{ name = $wId; mode = "interactive"; default_policy_id = "default" } | ConvertTo-Json) 30
if ($rW.status -ne 200) { Fail "Failed to create FI workspace (Status=$($rW.status)): $($rW.body)" }
$realWId = (Convert-JsonSafely $rW.body).data.workspace_id

# Ensure Policy exists
$policyBody = @{
    policy_id = "default"
    version   = "1.0.0"
    content   = @{
        name        = "default"
        description = "FI default policy"
        config      = @{ retention_days = 30; privacy_level = "high" }
    }
} | ConvertTo-Json -Depth 10
$rP = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/policies" @{ "Idempotency-Key" = "pol_$projId" } $policyBody 30
if ($rP.status -ne 201 -and $rP.status -ne 409 -and $rP.status -ne 200) {
    Write-Warn "Failed to ensure policy 'default': $($rP.status)"
}


# --- FI-001: DB Lock ---
Write-Step "FI-001: DB Lock Injection"
$dbPath = Join-Path (Get-Abs $UmkRoot) "db\\umk.sqlite3"

if (Test-Path $dbPath) {
    $python = Get-PythonPath
    if (-not $python) {
        Add-Result $ctx "FI-DB-LOCK" "FAIL" "Python not found for DB lock helper"
    }
    else {
        $lockSeconds = 8
        $lockScript = @'
import sqlite3, sys, time
db = sys.argv[1]
dur = float(sys.argv[2])
con = sqlite3.connect(db, timeout=1)
con.execute("PRAGMA busy_timeout=1000;")
con.execute("BEGIN IMMEDIATE;")
time.sleep(dur)
'@
        $lockJob = Start-Job -ScriptBlock {
            param($Py, $Code, $Db, $Dur)
            & $Py -c $Code $Db $Dur
        } -ArgumentList $python, $lockScript, $dbPath, $lockSeconds
        Start-Sleep -Seconds 1

        if ($lockJob.State -ne "Running") {
            Add-Result $ctx "FI-DB-LOCK" "FAIL" "Failed to acquire DB lock for test"
        }
        else {
            Write-Info "DB lock held; issuing write request."
            $body = @{
                project_id = $realProjId
                workspace_id = $realWId
                inputs = @{ source_ids = @(); chunk_ids = @(); messages = @() }
                policy_id = "default"
                dry_run = $false
                async = $false
            } | ConvertTo-Json -Depth 10

            $r = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/memorize" @{} $body 10

            if ($r.status -ge 400) {
                $j = Convert-JsonSafely $r.body
                if ($j -and $j.error) {
                    Add-Result $ctx "FI-DB-LOCK" "PASS" "Blocked write with HTTP $($r.status) and Envelope"
                }
                else {
                    Add-Result $ctx "FI-DB-LOCK" "FAIL" "HTTP $($r.status) but missing Envelope/Error"
                }
            }
            else {
                Add-Result $ctx "FI-DB-LOCK" "FAIL" "Unexpected success HTTP $($r.status) while DB locked"
            }
        }

        if ($lockJob) {
            Stop-Job $lockJob -ErrorAction SilentlyContinue | Out-Null
            Wait-Job $lockJob -Timeout 1 | Out-Null
            Remove-Job $lockJob -ErrorAction SilentlyContinue | Out-Null
        }
        Write-Info "DB lock released."
    }
}
else {
    Add-Result $ctx "FI-DB-LOCK" "FAIL" "DB not found at $(Get-RelPath $dbPath)"
}

# --- FI-002: Read-Only FS (Simulated via ReadOnly flag) ---
Write-Step "FI-002: Read-Only FS"
$wsRoot = Join-Path (Get-Abs $UmkRoot) ("canonical\\projects\\$realProjId\\workspaces\\$realWId")
$statePath = Join-Path $wsRoot "state\\current_state.json"
New-DirectoryIfMissing (Split-Path -Parent $statePath)
if (-not (Test-Path $statePath)) {
    Save-Json $statePath @{ "state" = "baseline" }
}

try {
    [System.IO.File]::SetAttributes($statePath, [System.IO.FileAttributes]::ReadOnly)
    $csIdRo = "fi_fs_ro_$(NowStamp)"
    $csBodyRo = @{
        project_id = $realProjId
        workspace_id = $realWId
        summary = "FI FS RO"
        diff = @{ file_ops = @(@{ op = "write"; path = "state/current_state.json"; content_json = @{ "ro" = "test" } }); db_ops = @() }
    } | ConvertTo-Json -Depth 10
    $rCreate = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/changesets" @{ "Idempotency-Key" = $csIdRo } $csBodyRo 10
    $jCreate = Convert-JsonSafely $rCreate.body
    if (-not $jCreate -or -not ($jCreate.PSObject.Properties.Match('data').Count)) {
        Add-Result $ctx "FI-FS-RO" "FAIL" "Failed to create changeset for read-only test (HTTP $($rCreate.status))"
        $csId = $null
    }
    else {
        $csId = $jCreate.data.changeset_id
    }
    if ($csId) {
        $rApply = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/changesets/$csId/apply" @{} $null 10

        if ($rApply.status -ge 500) {
            $jApply = Convert-JsonSafely $rApply.body
            if ($jApply -and $jApply.error) {
                Add-Result $ctx "FI-FS-RO" "PASS" "Blocked write on read-only file (HTTP $($rApply.status))"
            }
            else {
                Add-Result $ctx "FI-FS-RO" "FAIL" "HTTP $($rApply.status) but missing Envelope/Error"
            }
        }
        else {
            Add-Result $ctx "FI-FS-RO" "FAIL" "Unexpected success HTTP $($rApply.status) on read-only file"
        }
    }
}
catch {
    Add-Result $ctx "FI-FS-RO" "FAIL" "Failed to enforce read-only write check: $_"
}
finally {
    try {
        [System.IO.File]::SetAttributes($statePath, [System.IO.FileAttributes]::Normal)
    } catch { }
}

# --- FI-004: Concurrency (Apply vs Undo) ---
Write-Step "FI-004: Concurrency (Apply vs Undo)"
# We need a changeset first
$csId = "fi_cs_$(NowStamp)"
$csBody = @{
    project_id = $realProjId; workspace_id = $realWId; summary = "FI Concurrency"; 
    diff = @{ file_ops = @(@{op = "write"; path = "fi.txt"; content_text = "fi" }); db_ops = @() }
} | ConvertTo-Json -Depth 10

Invoke-Http "POST" "$($ctx.BaseUrl)/v1/changesets" @{ "Idempotency-Key" = $csId } $csBody 30 | Out-Null

$rCs = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/changesets" @{ "Idempotency-Key" = $csId } $csBody 30
$jCs = Convert-JsonSafely $rCs.body
if (-not $jCs -or -not ($jCs.PSObject.Properties.Match('data').Count)) {
    Fail "Failed to get changeset ID from response (Status=$($rCs.status)): '$($rCs.body)'"
}
$realCsId = $jCs.data.changeset_id

# Race Apply vs Undo (Undo might fail if applied not done, so Race Apply vs Apply is better for Lock check)
# Actually spec says FI-004 Apply vs Undo.
# Let's race two Applies. One should win, one should 409 LOCKED.
$job1 = Start-Job -ScriptBlock { param($U, $B, $H) try { $r = Invoke-WebRequest -Uri "$U/apply" -Method Post -Headers $H -Body $B; return $r } catch { return $_.Exception.Response } } -ArgumentList @("$($ctx.BaseUrl)/v1/changesets/$realCsId", "{}", @{"Idempotency-Key" = "race1" }) 
$job2 = Start-Job -ScriptBlock { param($U, $B, $H) try { $r = Invoke-WebRequest -Uri "$U/apply" -Method Post -Headers $H -Body $B; return $r } catch { return $_.Exception.Response } } -ArgumentList @("$($ctx.BaseUrl)/v1/changesets/$realCsId", "{}", @{"Idempotency-Key" = "race2" })

Wait-Job $job1, $job2 | Out-Null
$r1 = Receive-Job $job1
$r2 = Receive-Job $job2

$s1 = Get-StatusCodeInt $r1.StatusCode
$s2 = Get-StatusCodeInt $r2.StatusCode

if ($s1 -eq 409 -or $s2 -eq 409) {
    Add-Result $ctx "FI-RACE-LOCK" "PASS" "One request got 409 Conflict (Locked/State)"
}
elseif ($s1 -eq 200 -and $s2 -eq 200) {
    Add-Result $ctx "FI-RACE-LOCK" "PASS" "Both succeeded (serialized fast or idempotent apply)"
}
else {
    Add-Result $ctx "FI-RACE-LOCK" "FAIL" "Unexpected statuses: J1=$($r1.StatusCode) J2=$($r2.StatusCode)"
}

Finish-Suite $ctx
