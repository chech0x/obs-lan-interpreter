param(
    [Parameter(Mandatory=$true)][string]$ObsRoot,
    [Parameter(Mandatory=$true)][string]$Work,
    [switch]$FullProduct,
    [string]$CudaExtensionDir,
    [string]$CudaSourceDist,
    [ValidateSet('cpu','cuda')][string]$ExpectedBackend = 'cpu'
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (Test-Path -LiteralPath $Work) { throw 'Rehearsal requires a fresh isolated output directory' }
New-Item -ItemType Directory -Path $Work -ErrorAction Stop | Out-Null
$env:OBS_LAN_NATIVE_CAPTURE_ONLY = '1'
& (Join-Path $PSScriptRoot 'test-windows.ps1') -ObsRoot $ObsRoot -NativeThin -BuildStagedFeeder:$FullProduct
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$bin = Join-Path $repo '.obs-lab/bin'
$packages = Join-Path $Work 'packages'
$module = Join-Path $bin 'obs-lan-interpreter.dll'
$owner = Join-Path $bin 'windows-owner.exe'
$receipt = Join-Path $bin 'thin-build.json'
$pilot = Join-Path $repo 'target/release/pilot.exe'
$cudaPackage = @()
$testBackend = 'cpu'
if ($CudaExtensionDir) {
    if (!$FullProduct) { throw 'CUDA packages require the full product rehearsal' }
    if (!$CudaSourceDist) { throw 'CUDA packages require the corresponding pinned upstream source' }
    $cudaPackage = @('--cuda-extension-dir', (Resolve-Path -LiteralPath $CudaExtensionDir).ProviderPath,
                     '--cuda-source-dist', (Resolve-Path -LiteralPath $CudaSourceDist).ProviderPath)
    $testBackend = $ExpectedBackend
} elseif ($CudaSourceDist) {
    throw 'Provide a CUDA extension with its upstream source, or neither'
}
& python -B (Join-Path $repo 'pilot/windows_thin_package.py') $packages --module $module --pilot $pilot --owner $owner --normal-build-receipt $receipt @cudaPackage
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$zip = Join-Path $packages 'obs-lan-interpreter-windows-x64-private.zip'
$unpacked = Join-Path $Work 'expanded'
Expand-Archive -LiteralPath $zip -DestinationPath $unpacked
$scratchModule = Join-Path $unpacked 'plugins/obs-lan-interpreter/obs-lan-interpreter.dll'
$scratchData = Join-Path $unpacked 'plugins/obs-lan-interpreter/data'
& (Join-Path $bin 'smoke-load-windows.exe') $scratchModule $scratchData
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$extractedPilot = Join-Path $scratchData 'native-runtime/pilot.exe'
& python -B (Join-Path $repo 'pilot/test_captions_transport.py') $extractedPilot
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& python -B (Join-Path $repo 'pilot/test_sse_backpressure.py') $extractedPilot
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Output 'Windows production-mode ZIP, matching sources, extracted libOBS load and transport passed; this is not full GUI/runtime acceptance.'
if ($FullProduct) {
    $platforms = Join-Path $repo '.obs-lab/qt-sdk-6.11.1/plugins/platforms'
    if (!(Test-Path -LiteralPath (Join-Path $platforms 'qminimal.dll') -PathType Leaf)) {
        throw 'Verified Qt minimal platform absent; never use the desktop backend'
    }
    $pref = @{}
    foreach ($name in 'QT_QPA_PLATFORM','QT_QPA_PLATFORM_PLUGIN_PATH') {
        $pref[$name] = [Environment]::GetEnvironmentVariable($name)
    }
    $env:QT_QPA_PLATFORM = 'minimal'
    $env:QT_QPA_PLATFORM_PLUGIN_PATH = $platforms
    try {
        $front = Join-Path $bin 'frontend-fixture/obs-frontend-api.dll'
        $paths = @($front,$scratchModule,$scratchData) | ForEach-Object {
            '"' + (Resolve-Path -LiteralPath $_).Path + '"'
        }
        $tester = Start-Process -FilePath (Join-Path $bin 'smoke-product-dock-windows.exe') -ArgumentList $paths `
            -WorkingDirectory $bin -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $Work 'product-dock.stdout.log') `
            -RedirectStandardError (Join-Path $Work 'product-dock.stderr.log')
        if (!$tester.WaitForExit(20000)) {
            Stop-Process -InputObject $tester
            throw 'Exact Windows dock smoke timed out'
        }
        Get-Content -LiteralPath (Join-Path $Work 'product-dock.stdout.log')
        if ($tester.ExitCode -ne 0) {
            Get-Content -LiteralPath (Join-Path $Work 'product-dock.stderr.log')
            throw "Exact Windows dock smoke failed: $($tester.ExitCode)"
        }
    } finally {
        foreach ($name in $pref.Keys) {
            [Environment]::SetEnvironmentVariable($name,$pref[$name])
        }
    }
    # ONNX in the pinned runtime can fail at MAX_PATH. Use a short fresh
    # directory under the actual OS LocalAppData root (not the repository).
    $local = [Environment]::GetFolderPath('LocalApplicationData')
    $isolated = Join-Path $local ('oi' + [Guid]::NewGuid().ToString('N').Substring(0,4))
    $testPython = (Get-Command python).Source
    & $testPython -B (Join-Path $repo 'scripts/record_runtime_evidence.py') $zip windows-x64 `
        $testPython -B (Join-Path $repo 'pilot/check_windows_product_zip.py') $zip (Join-Path $bin 'feed-native.exe') $isolated --expect-whisper-backend $testBackend
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
