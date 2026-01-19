# Helper script to start UMK and automatically fall back if the default port is taken.
param(
  [int] $StartPort = 8787,
  [int] $MaxPort = 8800,
  [int] $PortStep = 1
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectDir = Split-Path -Parent $ScriptDir
Set-Location $ProjectDir

function Test-PortOpen([int]$port) {
  try {
    $conn = Test-NetConnection -ComputerName 127.0.0.1 -Port $port -WarningAction SilentlyContinue
    return $conn.TcpTestSucceeded
  } catch {
    return $false
  }
}

$currentPort = $StartPort
$chosenPort = $null
while ($currentPort -le $MaxPort) {
  if (-not (Test-PortOpen -port $currentPort)) {
    $chosenPort = $currentPort
    break
  }
  $currentPort += $PortStep
}

if (-not $chosenPort) {
  Write-Error "Failed to find a free port between $StartPort and $MaxPort"
  exit 1
}

Write-Host "Selected port $chosenPort (searched $StartPort..$MaxPort)"

$env:UMK_ROOT = ".\umk_data"
$env:UMK_PORT = "$chosenPort"
if (-not (Test-Path Env:UMK_LOG_FILE)) {
  $env:UMK_LOG_FILE = Join-Path $env:UMK_ROOT "logs\umk.jsonl"
}

Write-Host "Running UMK on $chosenPort using UMK_ROOT=$env:UMK_ROOT"
.venv\Scripts\python -m app.db.migrate

 $logsDir = Join-Path "." "artifacts\logs"
 if (-not (Test-Path $logsDir)) {
   New-Item -ItemType Directory -Path $logsDir -Force | Out-Null
 }

Start-Process -NoNewWindow -FilePath .venv\Scripts\python `
  -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port",$chosenPort `
  -RedirectStandardOutput (Join-Path $logsDir "uvicorn-$chosenPort.log") `
  -RedirectStandardError (Join-Path $logsDir "uvicorn-$chosenPort.err")

Write-Host "UMK server started (PID from Start-Process shows in PowerShell)."
