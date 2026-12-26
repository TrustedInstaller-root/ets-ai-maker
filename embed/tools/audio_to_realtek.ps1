$ErrorActionPreference = "SilentlyContinue"
$modRoot = Join-Path $PSScriptRoot "..\modules"
if (Test-Path $modRoot) { $env:PSModulePath = (Resolve-Path $modRoot).Path + ";" + $env:PSModulePath }
Import-Module AudioDeviceCmdlets
if (-not (Get-Module AudioDeviceCmdlets)) { exit 0 }
$d = Get-AudioDevice -List
$pb = $d | Where-Object { $_.Type -eq 'Playback' -and $_.Name -match 'Realtek|喇叭' } | Select-Object -First 1
$rc = $d | Where-Object { $_.Type -eq 'Recording' -and $_.Name -match '麦克风|Microphone' } | Select-Object -First 1
if ($pb) { Set-AudioDevice -Index $pb.Index | Out-Null }
if ($rc) { Set-AudioDevice -Index $rc.Index | Out-Null }
Write-Output ("playback=" + $pb.Name + " | recording=" + $rc.Name)
