# Register a standard, visible Task Scheduler entry for the current user.
[CmdletBinding()]
param(
    [string]$Data = (Join-Path $PSScriptRoot 'data'),
    [string]$Output = (Join-Path $PSScriptRoot 'outputs'),
    [string]$Python = (Get-Command python.exe -ErrorAction Stop).Source
)
$ErrorActionPreference = 'Stop'
$TaskName = 'ArcadeLab-Idle'
$Data = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Data)
$Output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
$Pythonw = Join-Path (Split-Path -Parent $Python) 'pythonw.exe'
$League = Join-Path $PSScriptRoot 'league.py'
if (!(Test-Path -LiteralPath $Pythonw -PathType Leaf)) { throw 'pythonw.exe is required.' }
foreach ($dir in @($Data, $Output)) {
    [void][System.IO.Directory]::CreateDirectory($dir)
}
$NodeExe = (Get-Command node.exe -ErrorAction Stop).Source
$FFmpegExe = (Get-Command ffmpeg.exe -ErrorAction Stop).Source
$Runtime = @{ node = $NodeExe; ffmpeg = $FFmpegExe }
$Runtime | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Data 'runtime.local.json') -Encoding UTF8
$Arguments = '-X utf8 "{0}" once --data "{1}" --output "{2}"' -f $League, $Data, $Output
$Action = New-ScheduledTaskAction -Execute $Pythonw -Argument $Arguments -WorkingDirectory $PSScriptRoot
$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$Settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 6) -MultipleInstances IgnoreNew -Priority 8 -StartWhenAvailable
$User = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited
$Description = 'Play open-source microgames when idle on AC power. Local silent highlights only.'
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Principal $Principal -Description $Description | Select-Object TaskName, State
Get-ScheduledTaskInfo -TaskName $TaskName | Select-Object NextRunTime, LastTaskResult
