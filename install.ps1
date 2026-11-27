# PhoneBox Web installer for Windows 10/11. Paste into a normal (not administrator) PowerShell window:
#
#   irm https://raw.githubusercontent.com/devii69493/PhoneBox-for-IOS/main/install.ps1 | iex
#
# It downloads the latest release from GitHub, checks it against the release's SHA256SUMS, puts it in
# %LOCALAPPDATA%\PhoneBox Web\app, starts the helper and sets it to start when you log in. Running it again updates
# it; your pairing and connected iPhones are kept.
$ErrorActionPreference = 'Stop'
$repo = 'devii69493/PhoneBox-for-IOS'

function Fail($message) { Write-Host "PhoneBox Web: $message" -ForegroundColor Red; exit 1 }

$python = $null
foreach ($candidate in @('py', 'python')) {
  $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
  if ($cmd) {
    $args3 = if ($candidate -eq 'py') { @('-3') } else { @() }
    & $cmd.Source @args3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) { $python = @($cmd.Source) + $args3; break }
  }
}
if (-not $python) { Fail 'Python 3.8 or newer is needed: install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then run this again.' }

$tag = $env:PBW_VERSION
if (-not $tag) { $tag = (Invoke-RestMethod "https://api.github.com/repos/$repo/releases/latest").tag_name }
$ver = $tag.TrimStart('v')
if ($ver -notmatch '^\d+\.\d+\.\d+$') { Fail "unexpected version '$tag'." }
Write-Host "PhoneBox Web $ver"

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("phonebox-web-" + [guid]::NewGuid())
New-Item -ItemType Directory $tmp | Out-Null
try {
  $zip = "PhoneBox-Web-$ver.zip"
  $url = "https://github.com/$repo/releases/download/v$ver"
  Write-Host "  downloading $zip ..."
  Invoke-WebRequest "$url/$zip" -OutFile (Join-Path $tmp $zip) -UseBasicParsing
  Invoke-WebRequest "$url/SHA256SUMS.txt" -OutFile (Join-Path $tmp 'SHA256SUMS.txt') -UseBasicParsing
  $want = (Get-Content (Join-Path $tmp 'SHA256SUMS.txt') | Where-Object { $_ -match "\s\*?$([regex]::Escape($zip))$" } | ForEach-Object { ($_ -split '\s+')[0] })
  $got = (Get-FileHash (Join-Path $tmp $zip) -Algorithm SHA256).Hash.ToLower()
  if (-not $want -or $want.ToLower() -ne $got) { Fail 'the download does not match the release checksum. Nothing was installed.' }
  Write-Host '  checksum OK'

  Expand-Archive (Join-Path $tmp $zip) (Join-Path $tmp 'unpacked')
  $src = Join-Path $tmp "unpacked\PhoneBox-Web-$ver"
  $app = if ($env:PBW_DIR) { $env:PBW_DIR } else { Join-Path $env:LOCALAPPDATA 'PhoneBox Web\app' }
  if (Test-Path $app) { Remove-Item -Recurse -Force $app }
  New-Item -ItemType Directory (Split-Path $app) -Force | Out-Null
  Copy-Item -Recurse $src $app
  Write-Host "  installed in $app"
} finally {
  Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}

if ($env:PBW_NO_START -eq '1') { Write-Host 'Not started (PBW_NO_START=1).'; exit 0 }

# starts the helper now (without a window) and whenever you log in
$exe = $python[0]; $rest = @($python | Select-Object -Skip 1)
& $exe @rest (Join-Path $app 'helper\phonebox_web.py') --autostart on

Write-Host ''
Write-Host 'Windows may ask whether Python may use the network: allow Private networks, or the iPhone cannot connect.'
try { Invoke-WebRequest 'http://127.0.0.1:8765/api/info' -UseBasicParsing -TimeoutSec 2 | Out-Null }
catch {
  Write-Host 'The PhoneBox desktop app is not running on this computer. Install it first:'
  Write-Host '  irm https://raw.githubusercontent.com/ersinkoc/phonebox/main/setup.ps1 | iex'
}
Start-Sleep -Seconds 2
Write-Host 'Done. Finish the setup at http://127.0.0.1:8780/setup'
Start-Process 'http://127.0.0.1:8780/setup'
