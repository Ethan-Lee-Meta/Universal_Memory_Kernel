<#
.SYNOPSIS
PERF-002 Load Test Suite
Verifies stability under concurrency (default 20 concurrent requests).

.USAGE
pwsh scripts/perf/perf_load.ps1 -Concurrency 20 -DurationSec 60
#>

param(
    [string]$BaseUrl = "http://127.0.0.1:7000",
    [string]$UmkRoot = $env:UMK_ROOT,
    [string]$OutDir,
    [int]$Concurrency = 20,
    [int]$DurationSec = 60
)

$ScriptDir = Split-Path $MyInvocation.MyCommand.Path
. (Join-Path $ScriptDir "..\common\TestUtils.ps1")

$ctx = Init-Suite "PERF-LOAD" $BaseUrl $UmkRoot $OutDir

# --- 1. Load Logic using Pwsh Jobs ---
function Invoke-Load([string]$TestId, [int]$LoadConcurrency, [int]$Seconds, [string]$ProjId, [string]$WorkId) {
    Write-Step "Running Load Test: $TestId (Concurrency=$LoadConcurrency, Duration=${Seconds}s)..."
    
    $endAt = (Get-Date).AddSeconds($Seconds)
    $scriptBlock = {
        param($BaseUrl, $EndAtStr, $CtxPId, $CtxWId)
        $endAt = [DateTime]::Parse($EndAtStr)
        $count = 0
        $errs = 0
        
        while ((Get-Date) -lt $endAt) {
            try {
                # Mixed workload: 80% search, 20% health
                $rnd = Get-Random -Minimum 0 -Maximum 10
                if ($rnd -lt 8) {
                    $u = "$BaseUrl/v1/search"
                    # Minimal payload to stress concurrency, not payload parsing
                    $b = @{
                        project_id   = $CtxPId
                        workspace_id = $CtxWId
                        query        = "load"
                        options      = @{ mode = "lex"; top_k = 1 }
                        filters      = @{ 
                            object_types = @("chunk")
                            kinds        = @("chunk")
                            scope        = "workspace"
                            time         = $null
                        }
                    } | ConvertTo-Json -Depth 5
                    $r = Invoke-WebRequest -Method Post -Uri $u -Body $b -ContentType "application/json" -ErrorAction SilentlyContinue
                    if ($r.StatusCode -lt 200 -or $r.StatusCode -ge 500) { $errs++ }
                }
                else {
                    $r = Invoke-WebRequest -Method Get -Uri "$BaseUrl/v1/health" -ErrorAction SilentlyContinue
                    if ($r.StatusCode -lt 200 -or $r.StatusCode -ge 300) { $errs++ }
                }
            }
            catch {
                $errs++
            }
            $count++
            Start-Sleep -Milliseconds 10 # Slight throttle to prevent self-DOS
        }
        return [pscustomobject]@{ count = $count; errors = $errs }
    }
    
    $jobs = @()
    $endAtStr = $endAt.ToString("o")
    for ($i = 0; $i -lt $LoadConcurrency; $i++) {
        $jobs += Start-Job -ScriptBlock $scriptBlock -ArgumentList @($ctx.BaseUrl, $endAtStr, $ProjId, $WorkId)
    }
    
    $results = Receive-Job -Job $jobs -Wait -AutoRemoveJob
    
    $totalReqs = 0
    $totalErrs = 0
    foreach ($r in $results) {
        $totalReqs += $r.count
        $totalErrs += $r.errors
    }
    
    $errRate = if ($totalReqs -gt 0) { [math]::Round($totalErrs / $totalReqs, 4) } else { 0 }
    
    # Check if envelope logic held up (mocked by using error rate < 1% for now as job-based deep inspect is hard)
    # Ideally, we'd log failures to file and inspect them, but for MVP load test, rate is primary signal.
    
    $status = if ($errRate -lt 0.01) { "PASS" } else { "FAIL" }
    Add-Result $ctx $TestId $status "Reqs=$totalReqs Errs=$totalErrs Rate=$($errRate*100)%"
    
    return [pscustomobject]@{ reqs = $totalReqs; errs = $totalErrs; rate = $errRate }
}

# --- 2. Execute ---
# Ensure project exists for search
$setupId = "load_setup_$(NowStamp)"
$rP = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/projects" @{ "Idempotency-Key" = $setupId } '{"name":"PERF_LOAD","domain":"general","default_policy_id":"default"}' 30
if ($rP.status -ne 200) { Fail "Failed to create project" }
$projectId = (Convert-JsonSafely $rP.body).data.project_id

Start-Sleep -Seconds 1

$rW = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/projects/$projectId/workspaces" @{ "Idempotency-Key" = "ws_$setupId" } '{"name":"PERF_LOAD_WS","mode":"interactive","default_policy_id":"default"}' 30
if ($rW.status -ne 200) { Fail "Failed to create workspace" }
$workspaceId = (Convert-JsonSafely $rW.body).data.workspace_id

$res = Invoke-Load "LOAD-MIXED-001" $Concurrency $DurationSec $projectId $workspaceId

Finish-Suite $ctx
