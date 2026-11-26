# Matrix Market Local Execution Agent - View Logs
# Run in PowerShell: .\scripts\logs.ps1

param(
    [int]$Lines = 50
)

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
$LogsDir = Join-Path $AgentDir "logs"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Matrix Market Local Execution Agent - Logs (last $Lines)" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

foreach ($name in @("agent.log", "agent_stdout.log", "agent_stderr.log")) {
    $path = Join-Path $LogsDir $name
    Write-Host "`n--- $name ---" -ForegroundColor Yellow
    if (Test-Path $path) {
        Get-Content $path -Tail $Lines
    } else {
        Write-Host "(no log file yet)" -ForegroundColor DarkGray
    }
}
