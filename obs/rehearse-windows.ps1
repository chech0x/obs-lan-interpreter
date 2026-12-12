param([Parameter(Mandatory=$true)][string]$ObsRoot, [Parameter(Mandatory=$true)][string]$Work)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (Test-Path -LiteralPath $Work) { throw 'Rehearsal requires a fresh isolated output directory' }
New-Item -ItemType Directory -Path $Work -ErrorAction Stop | Out-Null
$env:OBS_LAN_NATIVE_CAPTURE_ONLY = '1'
& (Join-Path $PSScriptRoot 'test-windows.ps1') -ObsRoot $ObsRoot -NativeThin
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$bin = Join-Path $repo '.obs-lab/bin'
$packages = Join-Path $Work 'packages'
$module = Join-Path $bin 'obs-lan-interpreter.dll'
$owner = Join-Path $bin 'windows-owner.exe'
$receipt = Join-Path $bin 'thin-build.json'
$pilot = Join-Path $repo 'target/release/pilot.exe'
& python -B (Join-Path $repo 'pilot/windows_thin_package.py') $packages --module $module --pilot $pilot --owner $owner --normal-build-receipt $receipt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$zip = Join-Path $packages 'obs-lan-interpreter-windows-x64-private.zip'
$unpacked = Join-Path $Work 'expanded'
Expand-Archive -LiteralPath $zip -DestinationPath $unpacked
$scratchModule = Join-Path $unpacked 'plugins/obs-lan-interpreter/obs-lan-interpreter.dll'
$scratchData = Join-Path $unpacked 'plugins/obs-lan-interpreter/data'
& (Join-Path $bin 'smoke-load-windows.exe') $scratchModule $scratchData
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& python -B (Join-Path $repo 'pilot/test_captions_transport.py') $pilot
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Output 'Windows production-mode ZIP, matching sources, extracted libOBS load and transport passed; this is not full GUI/runtime acceptance.'
