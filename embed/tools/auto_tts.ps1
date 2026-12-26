param([string]$PlanFile, [string]$OutDir, [int]$Rate = 0)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
if (-not (Test-Path $OutDir)) { New-Item -ItemType Directory -Force -Path $OutDir | Out-Null }
$plan = Get-Content $PlanFile -Raw -Encoding UTF8 | ConvertFrom-Json
if ($plan -isnot [array]) { $plan = @($plan) }
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
# 优先英文女声 Zira，其次任意 en-US / en-GB 语音，最后用系统默认语音
$voices = @()
try { $voices = $s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo } } catch { }
$picked = $null
foreach ($prefer in @(
    { param($v) $v.Name -like '*Zira*' },
    { param($v) $v.Culture.Name -eq 'en-US' -and $v.Gender -eq 'Female' },
    { param($v) $v.Culture.Name -eq 'en-US' },
    { param($v) $v.Culture.Name -like 'en*' }
)) {
    if ($picked) { break }
    $picked = $voices | Where-Object { & $prefer $_ } | Select-Object -First 1
}
if ($picked) {
    try { $s.SelectVoice($picked.Name) } catch { }
    Write-Output ("voice=" + $picked.Name)
} else {
    Write-Output "voice=default"
}
$s.Volume = 100
$ok = 0
$fail = 0
foreach ($p in $plan) {
    $f = Join-Path $OutDir $p.file
    try {
        if ([string]::IsNullOrWhiteSpace($p.text)) { throw "empty text" }
        $speakRate = if ($p.text.Length -gt 250) { 1 } else { 0 }
        if ($Rate -ne 0) { $speakRate = $Rate }
        $s.Rate = [Math]::Max(-10, [Math]::Min(10, $speakRate))
        $s.SetOutputToWaveFile($f)
        $s.Speak($p.text)
        $s.SetOutputToNull()
        $len = (Get-Item $f).Length
        if ($len -lt 1000) { throw "wav too small ($len)" }
        $ok++
        Write-Output ("{0} {1}" -f $p.file, $len)
    } catch {
        $fail++
        try { $s.SetOutputToNull() } catch { }
        Write-Output ("FAIL {0}: {1}" -f $p.file, $_.Exception.Message)
    }
}
try { $s.Dispose() } catch { }
Write-Output ("done ok={0} fail={1}" -f $ok, $fail)
if ($ok -eq 0 -and $fail -gt 0) { exit 1 }
exit 0
