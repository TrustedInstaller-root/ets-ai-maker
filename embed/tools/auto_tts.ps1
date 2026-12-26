param([string]$PlanFile, [string]$OutDir)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
if (-not (Test-Path $OutDir)) { New-Item -ItemType Directory -Force -Path $OutDir | Out-Null }
$plan = Get-Content $PlanFile -Raw -Encoding UTF8 | ConvertFrom-Json
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
try { $s.SelectVoice('Microsoft Zira Desktop') } catch { }
$s.Volume = 100
foreach ($p in $plan) {
  $f = Join-Path $OutDir $p.file
  $rate = if ($p.text.Length -gt 250) { 1 } else { 0 }
  $s.Rate = $rate
  $s.SetOutputToWaveFile($f)
  $s.Speak($p.text)
  $s.SetOutputToNull()
  Write-Output ("{0} {1}" -f $p.file, (Get-Item $f).Length)
}
$s.Dispose()
