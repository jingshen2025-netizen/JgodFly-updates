param([Parameter(Mandatory=$true)][string]$Role,
      [Parameter(Mandatory=$true)][long]$ConsoleHwnd,
      [switch]$Probe)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class RoleWindowTitle {
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr hwnd, StringBuilder text, int maxCount);
}
'@
$titleBuffer = New-Object System.Text.StringBuilder 512
[void][RoleWindowTitle]::GetWindowText([IntPtr]$ConsoleHwnd,$titleBuffer,$titleBuffer.Capacity)
$title = $titleBuffer.ToString()
$window = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$ConsoleHwnd)
if ($null -eq $window -or $title -notlike "*$Role*" -or
    $title -notlike '*控制台*') {
    Write-Output "CONSOLE_WINDOW_MISMATCH uia=$($null -ne $window) titleLength=$($title.Length) roleMatch=$($title -like "*$Role*") consoleMatch=$($title -like '*控制台*')"
    exit 2
}
$buttonCondition = New-Object System.Windows.Automation.AndCondition(
    (New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Button)),
    (New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::NameProperty, '停止运行')))
$buttons = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,$buttonCondition)
if ($Probe -and $buttons.Count -eq 0) { Write-Output 'ALREADY_STOPPED'; exit 0 }
if ($buttons.Count -ne 1) { Write-Output "STOP_BUTTON_MATCH_COUNT=$($buttons.Count)"; exit 3 }
if ($Probe) { Write-Output 'STOP_BUTTON_READY'; exit 0 }
$pattern = [System.Windows.Automation.InvokePattern]$buttons[0].GetCurrentPattern(
    [System.Windows.Automation.InvokePattern]::Pattern)
$pattern.Invoke()
Start-Sleep -Milliseconds 700
$stillRunning = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,$buttonCondition)
if ($stillRunning.Count -ne 0) { Write-Output 'STOP_NOT_CONFIRMED'; exit 4 }
Write-Output 'STOP_CONFIRMED'
