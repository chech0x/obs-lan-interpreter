param(
    [Parameter(Mandatory=$true)][string]$Work,
    [ValidateSet('cpu','cuda')][string]$ExpectedBackend = 'cpu'
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$workRoot = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Work)
if ($env:PROCESSOR_ARCHITECTURE -cne 'AMD64' -or (Test-Path -LiteralPath $workRoot)) {
    throw 'Windows x64 and a fresh work directory are required'
}
Push-Location -LiteralPath $repo
try {
    if ((git status --porcelain) -or $LASTEXITCODE -ne 0) { throw 'Build from a clean, committed checkout' }
    $commit = git rev-parse HEAD
    $env:OBS_LAN_CI_NATIVE_SMOKE = '1'
    $env:OBS_LAN_CHECK_FILTER_PARITY = '1'
    $env:RUSTUP_TOOLCHAIN = '1.100.1'
    $py = (Get-Command python -CommandType Application | Select-Object -First 1).Source
    & $py -B -c 'import sys; assert sys.version_info[:2] == (3, 12)'
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 x64 required' }
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
    $vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (!$vs) { throw 'Visual Studio 2022 C++ build tools required' }
    & (Join-Path $vs 'Common7/Tools/Launch-VsDevShell.ps1') -Arch amd64 -HostArch amd64 -SkipAutomaticLocation | Out-Null
    $cmake = Join-Path $vs 'Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin'
    if (!(Test-Path -LiteralPath (Join-Path $cmake 'cmake.exe'))) { throw 'Visual Studio CMake tools required' }
    $env:Path = "$cmake;$env:Path"
    $env:CUDA_PATH = Join-Path $env:ProgramFiles 'NVIDIA GPU Computing Toolkit/CUDA/v12.6'
    if (!(Test-Path -LiteralPath (Join-Path $env:CUDA_PATH 'bin/nvcc.exe'))) {
        throw 'Install CUDA Toolkit 12.6 Update 1 (NVCC 12.6.68); no CPU-only alternate build'
    }
    New-Item -ItemType Directory -Path $workRoot | Out-Null
    $zip = & $py -B scripts/fetch_obs.py windows-x64
    if ($LASTEXITCODE -ne 0) { throw 'Could not authenticate pinned OBS host' }
    $hostDir = Join-Path $workRoot 'obs-host'
    Expand-Archive -LiteralPath $zip -DestinationPath $hostDir
    $obs = @(Get-ChildItem -LiteralPath $hostDir -Filter obs.dll -Recurse -File |
        Where-Object { $_.Directory.Name -eq '64bit' -and $_.Directory.Parent.Name -eq 'bin' })
    if ($obs.Count -ne 1) { throw 'Expected exactly one bin/64bit/obs.dll in the pinned host' }
    & rustup toolchain install $env:RUSTUP_TOOLCHAIN --profile minimal --component rust-src
    if ($LASTEXITCODE -ne 0) { throw 'Pinned Rust plus sources required' }
    & cargo fetch --locked
    if ($LASTEXITCODE -ne 0) { throw 'Cargo dependency fetch failed' }
    & cargo build --locked --offline --release --bin pilot
    if ($LASTEXITCODE -ne 0) { throw 'Pilot build failed' }
    $sourceName = 'pywhispercpp-1.5.1.tar.gz'
    $source = Join-Path $workRoot $sourceName
    $metadata = Invoke-RestMethod -Uri 'https://pypi.org/pypi/pywhispercpp/1.5.1/json'
    $sdist = @($metadata.urls | Where-Object { $_.filename -ceq $sourceName -and $_.packagetype -ceq 'sdist' })
    if ($sdist.Count -ne 1 -or $sdist[0].url -cnotmatch '^https://files\.pythonhosted\.org/packages/[0-9a-f/]+/pywhispercpp-1\.5\.1\.tar\.gz$') {
        throw 'Unexpected pinned pywhispercpp source URL'
    }
    & curl.exe --fail --silent --show-error --proto '=https' --retry 3 --max-time 180 --output $source $sdist[0].url
    if ($LASTEXITCODE -ne 0) { throw 'Pinned CUDA source download failed' }
    $cuda = Join-Path $workRoot 'cuda'
    $log = Join-Path $workRoot 'cuda-build.log'
    try {
        & (Join-Path $repo 'pilot/build-windows-whisper-cuda.ps1') -Source $source -Output $cuda -Python $py -Jobs 4 *> $log
    } catch {
        Get-Content -LiteralPath $log -Tail 24
        throw
    }
    if (!(Test-Path -LiteralPath (Join-Path $cuda 'cuda-capabilities.json'))) { throw 'CUDA inventory not produced' }
    if ((git rev-parse HEAD) -ne $commit -or (git status --porcelain)) { throw 'Source changed during the build' }
    & (Join-Path $PSScriptRoot 'rehearse-windows.ps1') -ObsRoot $obs[0].Directory.Parent.Parent.FullName -Work (Join-Path $workRoot 'product') -FullProduct -CudaExtensionDir $cuda -CudaSourceDist $source -ExpectedBackend $ExpectedBackend
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
