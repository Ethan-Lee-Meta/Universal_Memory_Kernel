<#
.SYNOPSIS
PERF-001 Benchmark Suite
Establishes P50/P95/P99 latency baselines and verify metrics histograms.

.USAGE
pwsh scripts/perf/perf_benchmark.ps1 -BaseUrl http://127.0.0.1:7000 -UmkRoot E:\UMK -Samples 100
#>

param(
    [string]$BaseUrl = "http://127.0.0.1:7000",
    [string]$UmkRoot = $env:UMK_ROOT,
    [string]$OutDir,
    [int]$Samples = 200
)

$ScriptDir = Split-Path $MyInvocation.MyCommand.Path
. (Join-Path $ScriptDir "..\common\TestUtils.ps1")

$ctx = Init-Suite "PERF-BENCHMARK" $BaseUrl $UmkRoot $OutDir

# --- 1. Project Setup (Needed for search/memorize) ---
# We use a dedicated perf project to avoid polluting main data
Write-Step "Setup: Creating PERF project/workspace"
$setupReqId = "perf_setup_$(NowStamp)"
$projBody = @{ name = "PERF_BENCH"; domain = "general"; default_policy_id = "default" }
$r = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/projects" @{ "Idempotency-Key" = $setupReqId } ($projBody | ConvertTo-Json) 30
if ($r.status -ne 200) { Fail "Failed to create project: $($r.status)" }
$projectId = (Convert-JsonSafely $r.body).data.project_id

$wsBody = @{ name = "PERF_WS"; mode = "interactive"; default_policy_id = "default" }
$r = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/projects/$projectId/workspaces" @{ "Idempotency-Key" = "ws_$setupReqId" } ($wsBody | ConvertTo-Json) 30
if ($r.status -ne 200) { Fail "Failed to create workspace: $($r.status)" }
$workspaceId = (Convert-JsonSafely $r.body).data.workspace_id

# Ensure Policy exists
$policyBody = @{
    policy_id = "default"
    version   = "1.0.0"
    content   = @{
        name        = "default"
        description = "Perf default policy"
        config      = @{
            retention_days = 30
            privacy_level  = "high"
        }
    }
} | ConvertTo-Json
$rP = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/policies" @{ "Idempotency-Key" = "pol_$setupReqId" } $policyBody 30
# 201 Created or 409 Conflict (idempotent), or 200 OK (update) are all fine
if ($rP.status -ne 201 -and $rP.status -ne 409 -and $rP.status -ne 200) {
    Write-Warning "Failed to ensure policy 'default': $($rP.status)"
}

Write-Info "Project: $projectId / Workspace: $workspaceId"

# --- Helper: Measure-Latency ---
function Measure-Latency([string]$Name, [scriptblock]$Action) {
    $latencies = New-Object System.Collections.Generic.List[double]
    $errors = 0
    
    Write-Step "Measuring $Name (N=$Samples)..."
    for ($i = 0; $i -lt $Samples; $i++) {
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        try {
            $ok = & $Action
            $sw.Stop()
            if ($ok) { 
                $latencies.Add($sw.Elapsed.TotalMilliseconds) 
            }
            else {
                $errors++
            }
        }
        catch {
            $errors++
        }
        
        if ($i % 50 -eq 0) { Write-Host -NoNewline "." }
    }
    Write-Host ""
    
    $count = $latencies.Count
    if ($count -eq 0) {
        return @{ p50 = 0; p95 = 0; p99 = 0; errors = $errors; count = 0 }
    }
    
    $sorted = $latencies | Sort-Object
    $p50Index = [math]::Floor($count * 0.50)
    $p95Index = [math]::Floor($count * 0.95)
    $p99Index = [math]::Floor($count * 0.99)
    
    # Clamping just in case
    if ($p95Index -ge $count) { $p95Index = $count - 1 }
    if ($p99Index -ge $count) { $p99Index = $count - 1 }

    $p50 = $sorted[[int]$p50Index]
    $p95 = $sorted[[int]$p95Index]
    $p99 = $sorted[[int]$p99Index]
    
    Write-Info "$Name Result: P50=$([math]::Round($p50,2))ms P95=$([math]::Round($p95,2))ms Errors=$errors"
    
    return @{ 
        p50    = [math]::Round($p50, 2); 
        p95    = [math]::Round($p95, 2); 
        p99    = [math]::Round($p99, 2);
        errors = $errors
        count  = $count
    }
}

# --- 2. Benchmark Definitions ---

# A. Search (Lexical, empty db is fine for latency floor)
$searchStats = Measure-Latency "POST /v1/search" {
    $body = @{
        project_id   = $projectId
        workspace_id = $workspaceId
        query        = "benchmark"
        options      = @{ mode = "lex"; top_k = 5 }
        filters      = @{ 
            object_types = @("chunk")
            kinds        = @("chunk")
            scope        = "workspace"
            time         = $null
        }
    } | ConvertTo-Json -Depth 10
    
    $res = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/search" @{} $body 10
    if ($res.status -lt 200 -or $res.status -ge 300) {
        Write-Host "Search Failed: $($res.status) ($($res.reason)) - $($res.body)" -ForegroundColor Red
        return $false
    }
    return $true
}

# B. ContextPack (Budget calc overhead)
$cpStats = Measure-Latency "POST /v1/contextpacks" {
    $body = @{
        project_id   = $projectId
        workspace_id = $workspaceId
        query        = "benchmark"
        task         = @{ mode = "general"; instruction = "test"; constraints = @(); tooling_needed = $false }
        policy_id    = "default"
        budget       = @{ max_tokens = 1000 }
        options      = @{ deep_retrieve = @{ enabled = $false }; graph_expand = @{ enabled = $false } }
    } | ConvertTo-Json -Depth 10
    
    $res = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/contextpacks" @{} $body 30
    if ($res.status -lt 200 -or $res.status -ge 300) {
        Write-Host "CtxPack Failed: $($res.status) ($($res.reason)) - $($res.body)" -ForegroundColor Red
        return $false
    }
    return $true
}

# C. Memorize (Governance overhead - dry run)
$memStats = Measure-Latency "POST /v1/memorize" {
    $body = @{
        project_id   = $projectId
        workspace_id = $workspaceId
        inputs       = @{ source_ids = @(); chunk_ids = @(); messages = @() }
        dry_run      = $true
    } | ConvertTo-Json -Depth 10
    
    $res = Invoke-Http "POST" "$($ctx.BaseUrl)/v1/memorize" @{} $body 30
    return ($res.status -ge 200 -and $res.status -lt 300)
}

# --- 3. Save Summary ---
$summary = @{
    search_latency_ms      = $searchStats
    contextpack_latency_ms = $cpStats
    memorize_latency_ms    = $memStats
}
Save-Json (Join-Path $ctx.OutDir "summaries\perf_benchmark.json") $summary

# --- 4. Validate Metrics Histograms ---
Write-Step "Validating /v1/metrics histograms..."
$rMetrics = Invoke-Http "GET" "$($ctx.BaseUrl)/v1/metrics" @{} $null 10
if ($rMetrics.status -eq 200) {
    Save-Text (Join-Path $ctx.OutDir "responses\metrics.raw.json") $rMetrics.body
    $j = Convert-JsonSafely $rMetrics.body
    $histos = $j.data.histograms
    
    if (-not $histos) {
        Add-Result $ctx "PERF-METRICS" "FAIL" "No histograms found in metrics response"
    }
    else {
        $checks = @("search_latency_ms", "contextpack_latency_ms")
        $missing = @()
        foreach ($k in $checks) {
            if (-not $histos.$k) { $missing += $k }
        }
        
        if ($missing.Count -gt 0) {
            Add-Result $ctx "PERF-METRICS" "FAIL" "Missing histograms: $($missing -join ', ')"
        }
        else {
            Add-Result $ctx "PERF-METRICS" "PASS" "All required histograms present"
        }
    }
}
else {
    Add-Result $ctx "PERF-METRICS" "FAIL" "Failed to fetch metrics: $($rMetrics.status)"
}

# --- Report Results ---
if ($searchStats.errors -eq 0) { Add-Result $ctx "PERF-SEARCH" "PASS" "Search P95: $($searchStats.p95)ms" }
else { Add-Result $ctx "PERF-SEARCH" "FAIL" "Errors: $($searchStats.errors)" }

if ($cpStats.errors -eq 0) { Add-Result $ctx "PERF-CTXPACK" "PASS" "ContextPack P95: $($cpStats.p95)ms" }
else { Add-Result $ctx "PERF-CTXPACK" "FAIL" "Errors: $($cpStats.errors)" }

Finish-Suite $ctx
