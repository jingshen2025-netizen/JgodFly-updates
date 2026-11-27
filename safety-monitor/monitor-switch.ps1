param([Parameter(Mandatory=$true)][ValidateSet('Enable','Disable')][string]$Action)
$flag = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'disabled.flag'
if ($Action -eq 'Disable') {
    New-Item -ItemType File -Path $flag -Force | Out-Null
    Write-Host 'Monitor disabled. Game and assistant remain running.'
} else {
    Remove-Item -LiteralPath $flag -ErrorAction SilentlyContinue
    Write-Host 'Monitor enabled.'
}
