$ErrorActionPreference = "SilentlyContinue"
$modRoot = Join-Path $PSScriptRoot "..\modules"
if (Test-Path $modRoot) { $env:PSModulePath = (Resolve-Path $modRoot).Path + ";" + $env:PSModulePath }
Import-Module AudioDeviceCmdlets
if (-not (Get-Module AudioDeviceCmdlets)) { Write-Output "no AudioDeviceCmdlets module"; exit 0 }
$d = Get-AudioDevice -List
$pb = $d | Where-Object { $_.Type -eq 'Playback' -and $_.Name -like '*CABLE Input*' } | Select-Object -First 1
$rc = $d | Where-Object { $_.Type -eq 'Recording' -and $_.Name -like '*CABLE Output*' } | Select-Object -First 1
if (-not $pb -and -not $rc) { Write-Output "no VB-Audio cable device found"; exit 0 }
if ($pb) { Set-AudioDevice -Index $pb.Index | Out-Null }
if ($rc) { Set-AudioDevice -Index $rc.Index | Out-Null }
try { Set-AudioDevice -PlaybackVolume 100 | Out-Null } catch {}
Write-Output ("playback=" + $(if ($pb) { $pb.Name } else { "(none)" }) + " | recording=" + $(if ($rc) { $rc.Name } else { "(none)" }))
