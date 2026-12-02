#requires -version 5.1
<#
.SYNOPSIS
    Register (or remove) the Agent OS scheduled tasks for the current user.

.DESCRIPTION
    Daily  : run_pipeline.py --mode daily   (skill scan + dashboard + vault index)
    Weekly : run_pipeline.py --mode weekly  (consistency check + weekly report + backup)

    Output is appended to logs\pipeline_daily.log / logs\pipeline_weekly.log.

.EXAMPLE
    pwsh -File agent_os\register_scheduled_tasks.ps1 -Register
    pwsh -File agent_os\register_scheduled_tasks.ps1 -Register -DailyTime 08:30 -WeeklyTime 21:00
    pwsh -File agent_os\register_scheduled_tasks.ps1 -Unregister
    pwsh -File agent_os\register_scheduled_tasks.ps1 -List
#>
[CmdletBinding()]
param(
    [switch]$Register,
    [switch]$Unregister,
    [switch]$List,
    [string]$DailyTime = '09:00',
    [string]$WeeklyTime = '20:00',
    [string]$Python
)

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $root 'agent_os.db')) -and -not (Test-Path (Join-Path $root 'agent_os'))) {
    throw "Run this script from inside the dsh-blue workspace (agent_os/ not found)."
}

if (-not $Python) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $Python = $cmd.Source } else { throw "python not found on PATH; pass -Python <path>." }
}
if (-not (Test-Path $Python)) { throw "Python executable not found: $Python" }

$dailyTask  = 'AgentOS-Daily'
$weeklyTask = 'AgentOS-Weekly'
$logDir     = Join-Path $root 'logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null

function New-AgentTask {
    param(
        [string]$TaskName,
        [string]$Mode,
        [string]$LogFile,
        $Trigger,
        [string]$Description
    )
    # Use cmd.exe for redirection: PowerShell 5.1 decodes native-command output with the
    # console codepage (GBK) and would double-encode the UTF-8 that python prints.
    $inner = "set PYTHONIOENCODING=utf-8&& set PYTHONUTF8=1&& `"$Python`" `"agent_os\run_pipeline.py`" --mode $Mode >> `"$LogFile`" 2>&1"
    $action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$inner`"" -WorkingDirectory $root
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $Trigger `
        -Settings $settings -Principal $principal -Description $Description -Force | Out-Null
    Write-Host "Registered: $TaskName ($Mode)" -ForegroundColor Green
}

if ($List) {
    Get-ScheduledTask -TaskName 'AgentOS-*' -ErrorAction SilentlyContinue |
        Select-Object TaskName, State, @{n = 'NextRun'; e = { (Get-ScheduledTaskInfo $_.TaskName).NextRunTime } } |
        Format-Table -AutoSize
    return
}

if ($Unregister) {
    foreach ($name in @($dailyTask, $weeklyTask)) {
        if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $name -Confirm:$false
            Write-Host "Removed: $name" -ForegroundColor Yellow
        }
    }
    return
}

if (-not $Register) {
    Write-Host "Nothing to do. Use -Register, -Unregister or -List." -ForegroundColor Cyan
    Write-Host "  python : $Python"
    Write-Host "  root   : $root"
    Write-Host "  daily  : $DailyTime   weekly: Sunday $WeeklyTime"
    return
}

$dailyTrigger = New-ScheduledTaskTrigger -Daily -At $DailyTime
$weeklyTrigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At $WeeklyTime

New-AgentTask -TaskName $dailyTask -Mode 'daily' -LogFile (Join-Path $logDir 'pipeline_daily.log') `
    -Trigger $dailyTrigger -Description 'Agent OS daily: scan projects/resume/code, rate skills, render dashboard, index vault'

New-AgentTask -TaskName $weeklyTask -Mode 'weekly' -LogFile (Join-Path $logDir 'pipeline_weekly.log') `
    -Trigger $weeklyTrigger -Description 'Agent OS weekly: resume consistency check, weekly report, backup'

Write-Host "`nTip: run once now with:" -ForegroundColor Cyan
Write-Host "  Start-ScheduledTask -TaskName $dailyTask" -ForegroundColor DarkGray
