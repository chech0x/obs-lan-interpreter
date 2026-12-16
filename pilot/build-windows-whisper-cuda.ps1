# Build the optional private CUDA extension from pinned upstream source, never in an OBS install.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Source,
    [Parameter(Mandatory)][string] $Output,
    [Parameter(Mandatory)][string] $Python,
    [ValidateRange(1, 16)][int] $Jobs = 2
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-Checked {
    param([string] $Tool, [string[]] $ToolArgs)
    & $Tool @ToolArgs
    if ($LASTEXITCODE -ne 0) { throw "$Tool exited $LASTEXITCODE" }
}

$Source = (Resolve-Path -LiteralPath $Source).ProviderPath
$Python = (Get-Command -CommandType Application $Python).Source
$Output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
if (Test-Path -LiteralPath $Output) { throw 'Output must be a new directory' }
$expected = '5df897e5dd9d9f16804fc937bd85b9f5880a0b29a55f8843585e0e03d76195e5'
if ((Get-FileHash -LiteralPath $Source -Algorithm SHA256).Hash -ine $expected) {
    throw 'Expected the pinned PyPI pywhispercpp 1.5.1 source distribution'
}
Invoke-Checked $Python @('-I', '-c', 'import sys, sysconfig; assert sys.version_info[:2] == (3, 12) and sysconfig.get_platform() == ''win-amd64''')
if (!$env:CUDA_PATH) { throw 'Point CUDA_PATH at the installed CUDA 12 Toolkit' }
$toolkit = (Resolve-Path -LiteralPath $env:CUDA_PATH).ProviderPath
$nvcc = Join-Path $toolkit 'bin/nvcc.exe'
$cuobjdump = Join-Path $toolkit 'bin/cuobjdump.exe'
$nvccVersion = Invoke-Checked $nvcc @('--version')
if (($nvccVersion -join "`n") -notmatch '\bV12\.6\.68\b') { throw 'CUDA Toolkit 12.6 Update 1 (NVCC 12.6.68) is required' }

$sass = @('75','80','86','89','90')
$ptx = @('90')
$targets = (@($sass | ForEach-Object { "$_-real" }) + @($ptx | ForEach-Object { "$_-virtual" })) -join ';'
$parent = (Resolve-Path -LiteralPath (Split-Path -Parent $Output)).ProviderPath
$staging = Join-Path $parent ('.cuda-build-' + [guid]::NewGuid().ToString('N'))
# Preserve CMake logs and compiler evidence under a fresh directory.
$null = New-Item -ItemType Directory -Path $staging
Write-Host "CUDA scratch build: $staging"
Invoke-Checked 'tar.exe' @('-xf', $Source, '-C', $staging)
$upstream = Join-Path $staging 'pywhispercpp-1.5.1'
$build = Join-Path $staging 'build'
$payload = Join-Path $staging 'payload'
$null = New-Item -ItemType Directory -Path $payload
$cmakeArgs = @(
    '-S', $upstream, '-B', $build, '-G', 'Visual Studio 17 2022', '-A', 'x64',
    '-T', "cuda=$toolkit", "-DCUDAToolkit_ROOT=$toolkit", "-DPython_EXECUTABLE=$Python",
    '-DPYBIND11_FINDPYTHON=ON', '-DBUILD_SHARED_LIBS=OFF', '-DGGML_NATIVE=OFF',
    '-DGGML_OPENMP=OFF', '-DGGML_CUDA=ON', '-DGGML_BACKEND_DL=OFF',
    '-DWHISPER_BUILD_TESTS=OFF', '-DWHISPER_BUILD_EXAMPLES=OFF', '-DWHISPER_BUILD_SERVER=OFF',
    "-DCMAKE_CUDA_ARCHITECTURES=$targets",
    "-DCMAKE_LIBRARY_OUTPUT_DIRECTORY_RELEASE=$payload"
)
Invoke-Checked 'cmake.exe' $cmakeArgs
Invoke-Checked 'cmake.exe' @('--build', $build, '--config', 'Release', '--parallel', "$Jobs", '--target', '_pywhispercpp')
$name = '_pywhispercpp.cp312-win_amd64.pyd'
$extension = Join-Path $payload $name
$native = (Invoke-Checked $cuobjdump @('--list-elf', $extension)) -join "`n"
$virtual = (Invoke-Checked $cuobjdump @('--list-ptx', $extension)) -join "`n"
foreach ($arch in $sass) {
    if ($native -notmatch "(?<![A-Za-z0-9])sm_${arch}(?![A-Za-z0-9])") {
        throw "CUDA extension has no native instructions for SM $arch"
    }
}
foreach ($arch in $ptx) {
    if ($virtual -notmatch "(?<![A-Za-z0-9])(?:sm|compute)_${arch}(?![A-Za-z0-9])") {
        throw "CUDA extension has no generic PTX for SM $arch"
    }
}
$digest = (Get-FileHash -LiteralPath $extension -Algorithm SHA256).Hash.ToLowerInvariant()
$receipt = [ordered]@{
    schema_version = 1; cuda_abi_major = 12; sass = $sass; ptx = $ptx; extension_sha256 = $digest
}
Set-Content -LiteralPath (Join-Path $payload 'extension.sha256') -Value "$digest  $name" -Encoding ascii
Set-Content -LiteralPath (Join-Path $payload 'cuda-capabilities.json') -Value ($receipt | ConvertTo-Json) -Encoding ascii
# Emit exactly the private packaging inventory, nothing from the toolkit or CMake's other outputs.
$expectedFiles = @($name, 'extension.sha256', 'cuda-capabilities.json') | Sort-Object
$actualFiles = @(Get-ChildItem -LiteralPath $payload -Force | Select-Object -ExpandProperty Name | Sort-Object)
if (@(Compare-Object -ReferenceObject $expectedFiles -DifferenceObject $actualFiles).Count -ne 0) {
    throw 'Unexpected output in CUDA extension inventory'
}
Move-Item -LiteralPath $payload -Destination $Output
