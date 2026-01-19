# Run UMK API Server
# Usage: .\scripts\run-server.ps1

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectDir = Split-Path -Parent $ScriptDir
Set-Location $ProjectDir

# Set default environment
if (-not (Test-Path Env:UMK_ROOT)) {
    $Env:UMK_ROOT = ".\umk_data"
}
if (-not (Test-Path Env:UMK_PORT)) {
    $Env:UMK_PORT = "7000"
}
if (-not (Test-Path Env:UMK_LOG_FILE)) {
    $Env:UMK_LOG_FILE = Join-Path $Env:UMK_ROOT "logs\umk.jsonl"
}

Write-Host "Starting UMK API Server..."
Write-Host "  Root: $Env:UMK_ROOT"
Write-Host "  Port: $Env:UMK_PORT"

# Ensure venv exists
if (-not (Test-Path ".venv")) {
    Write-Error "Virtual environment not found in .venv. Please run setup first."
}

# Run server
& .venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port $Env:UMK_PORT --reload
