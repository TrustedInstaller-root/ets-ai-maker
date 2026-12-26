$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$rt = Join-Path $root "runtime"
$logDir = Join-Path $root "log"
if (-not (Test-Path $rt)) { New-Item -ItemType Directory -Force -Path $rt | Out-Null }
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Force -Path $logDir | Out-Null }
$logFile = Join-Path $logDir "install_node.log"
$out = Join-Path $rt "node.exe"
"[$((Get-Date).ToString('HH:mm:ss'))] start install node" | Out-File $logFile -Append -Encoding UTF8
if (Test-Path $out) { "already exists: $out" | Out-File $logFile -Append -Encoding UTF8; exit 0 }
$urls = @("https://nodejs.org/dist/v24.19.0/win-x64/node.exe", "https://nodejs.org/dist/v22.14.0/win-x64/node.exe")
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
foreach ($u in $urls) {
  try {
    "downloading $u" | Out-File $logFile -Append -Encoding UTF8
    Invoke-WebRequest -Uri $u -OutFile $out -UseBasicParsing -TimeoutSec 300
    if ((Test-Path $out) -and ((Get-Item $out).Length -gt 1000000)) { "OK downloaded to $out" | Out-File $logFile -Append -Encoding UTF8; exit 0 }
  } catch { "download failed: $($_.Exception.Message)" | Out-File $logFile -Append -Encoding UTF8 }
}
"install failed" | Out-File $logFile -Append -Encoding UTF8
exit 1
