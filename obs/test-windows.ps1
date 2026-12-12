param(
    [string]$ObsRoot = (Join-Path $env:ProgramFiles 'obs-studio'),
    [string]$PackageVersion = '',
    [switch]$NativeFixture,
    [switch]$NativeThin,
    [switch]$BuildStagedFeeder
)

$ErrorActionPreference = 'Stop'
if ($BuildStagedFeeder -and !$NativeThin) { throw 'External feeder requires the normal thin build' }
if (($NativeFixture -or $NativeThin) -and $PackageVersion) { throw 'Native test or private thin builds do not use the release packaging path' }
if ($NativeFixture -and $NativeThin) { throw 'Select one native build mode' }
$project = Split-Path -Parent $PSScriptRoot
$lab = Join-Path $project '.obs-lab'
$spec = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'buildspec.json') -Raw | ConvertFrom-Json
$version = $spec.version
$sourceTop = "obs-studio-$version-sources"
$sourceRoot = Join-Path $lab 'source'
$sdk = Join-Path $sourceRoot "$sourceTop\libobs"
if (!(Test-Path -LiteralPath (Join-Path $sdk 'obs.h'))) {
    New-Item -ItemType Directory -Path $sourceRoot -Force | Out-Null
    $archive = & python (Join-Path $project 'scripts\fetch_obs.py') source
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & tar.exe -xzf $archive -C $sourceRoot "$sourceTop/libobs"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$bin = Join-Path $ObsRoot 'bin\64bit'
if (!(Test-Path -LiteralPath (Join-Path $bin 'obs.dll'))) { throw "Missing x64 OBS runtime: $bin" }
$labbin = Join-Path $lab 'bin'
New-Item -ItemType Directory -Path $labbin -Force | Out-Null
Copy-Item -Path "$bin\*.dll" -Destination $labbin -Force
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$vs) { throw 'VS C++ x64 build tools not found' }
& (Join-Path $vs 'Common7\Tools\Launch-VsDevShell.ps1') -Arch amd64 -HostArch amd64 -SkipAutomaticLocation | Out-Null
Push-Location -LiteralPath $labbin
try {
    $exports = & dumpbin.exe /exports (Join-Path $labbin 'obs.dll')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $names = $exports | ForEach-Object { if ($_ -match '^\s+\d+\s+[0-9A-Fa-f]+\s+[0-9A-Fa-f]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*$') { $Matches[1] } }
    if ('obs_startup' -notin $names -or 'obs_source_output_audio' -notin $names) { throw 'Could not parse exports' }
    @('LIBRARY obs.dll','EXPORTS') + $names | Set-Content -Path 'obs-import.def' -Encoding ASCII
    & lib.exe /nologo /def:obs-import.def /machine:x64 /out:obs-import.lib
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & cl.exe /nologo /std:c11 /MT /O2 /W4 (Join-Path $PSScriptRoot 'test-windows-pcm-socket.c') /link /OUT:test-windows-pcm-socket.exe Ws2_32.lib
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & .\test-windows-pcm-socket.exe
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    $module = 'obs-lan-interpreter.dll'
    $inc = "/I$sdk"
    $local = "/I$PSScriptRoot"
    $inputs = @((Join-Path $PSScriptRoot 'plugin.c'))
    if ($NativeFixture -or $NativeThin) {
        $inputs += '/DOBS_LAN_BUNDLED_COMPANION=1',(Join-Path $PSScriptRoot 'native_windows.c')
    }
    if ($NativeFixture) { $inputs += '/DOBS_LAN_NATIVE_WINDOWS_TEST=1' }
    $dockLink = @()
    if ($NativeThin -or $NativeFixture) {
        $qtArchive = & python -B (Join-Path $project 'scripts/fetch_obs.py') windows-qt6-x64
        if ($LASTEXITCODE) { throw 'Official OBS Qt SDK fetch failed' }
        $qtSdk = Join-Path $lab 'qt-sdk-6.11.1'
        if (!(Test-Path -LiteralPath (Join-Path $qtSdk 'lib/Qt6Widgets.lib'))) {
            & python -B (Join-Path $project 'scripts/extract_obs_qt.py') $qtArchive $qtSdk
            if ($LASTEXITCODE) { throw 'Failed preparing pinned Qt headers and imports' }
        }
        $qtIncludes = @('include','include/QtCore','include/QtGui','include/QtWidgets') |
            ForEach-Object { "/I" + (Join-Path $qtSdk $_) }
        $qtImports = @('Qt6Widgets.lib','Qt6Gui.lib','Qt6Core.lib') |
            ForEach-Object { Join-Path $qtSdk "lib/$_" }
        & cl.exe /nologo /utf-8 /std:c++17 /Zc:__cplusplus /permissive- /EHsc /MD /O2 /c @qtIncludes (Join-Path $PSScriptRoot 'panel-windows.cpp') /Fointerpreter-dock.obj
        if ($LASTEXITCODE) { throw 'OBS Interpreter dock compile failed' }
        $inputs += '/DOBS_LAN_WINDOWS_DOCK=1','interpreter-dock.obj'
        $dockLink = $qtImports
        if ($NativeThin) {
            & cl.exe /nologo /utf-8 /std:c++17 /Zc:__cplusplus /permissive- /EHsc /MD /O2 @qtIncludes (Join-Path $PSScriptRoot 'smoke-panel-windows.cpp') interpreter-dock.obj @qtImports /link /OUT:smoke-panel-windows.exe
            if ($LASTEXITCODE) { throw 'Native floating dock test build failed' }
            if ($BuildStagedFeeder) {
                New-Item -ItemType Directory -Path 'frontend-fixture' -Force | Out-Null
                $dockSmoke = Join-Path $PSScriptRoot 'smoke-product-dock-windows.cpp'
                & cl.exe /nologo /LD /utf-8 /std:c++17 /Zc:__cplusplus /permissive- /EHsc /MD /O2 /DFRONTEND_ADAPTER=1 @qtIncludes $dockSmoke @qtImports /link /OUT:frontend-fixture/obs-frontend-api.dll
                if ($LASTEXITCODE) { throw 'Could not compile isolated frontend ABI adapter' }
                & cl.exe /nologo /utf-8 /std:c++17 /Zc:__cplusplus /permissive- /EHsc /MD /O2 @qtIncludes $inc $dockSmoke @qtImports obs-import.lib /link /OUT:smoke-product-dock-windows.exe
                if ($LASTEXITCODE) { throw 'Could not compile exact ZIP dock fixture' }
            }
        }
    }
    & cl.exe /nologo /std:c11 /experimental:c11atomics /MD /O2 /LD $inc $local @inputs obs-import.lib @dockLink /link "/OUT:$module"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $headers = & dumpbin.exe /headers $module
    if ($LASTEXITCODE -ne 0 -or !($headers -match '8664 machine \(x64\)')) { throw 'Plugin is not x64' }
    $deps = & dumpbin.exe /dependents $module
    if ($LASTEXITCODE -ne 0 -or !($deps -match '^\s+obs\.dll\s*$')) { throw 'Plugin does not link to obs.dll' }
    foreach ($line in $deps) {
        if ($line -match '^\s+([A-Za-z0-9._-]+\.dll)\s*$') {
            $d = $Matches[1]
            if ($d -notlike 'api-ms-win-*' -and !(Test-Path -LiteralPath (Join-Path $labbin $d)) -and !(Test-Path -LiteralPath (Join-Path $env:SystemRoot "System32\$d"))) {
                throw "Unresolved Windows dependency: $d"
            }
        }
    }

    if (!$NativeThin) {
    & cl.exe /nologo /std:c11 /MD /O2 $inc $local (Join-Path $PSScriptRoot 'smoke.c') obs-import.lib /link /OUT:smoke-capture.exe
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ($NativeFixture) { $env:OBS_LAN_NATIVE_CAPTURE_ONLY = '1' }
    & .\smoke-capture.exe "./$module" '.'
    $captureExit = $LASTEXITCODE
    if ($NativeFixture) { Remove-Item Env:OBS_LAN_NATIVE_CAPTURE_ONLY }
    if ($captureExit -ne 0) { exit $captureExit }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    }
    if ($NativeFixture -or $BuildStagedFeeder) {
        & cl.exe /nologo /std:c11 /MD /O2 /DOBS_LAN_FIXTURE_STAGED_FEED=1 $inc $local (Join-Path $project 'pilot\feed-obs.c') obs-import.lib /link /OUT:feed-native.exe
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    if ($NativeFixture -or $NativeThin) {
        $ownerFlags = @()
        if ($NativeFixture) { $ownerFlags += '/DOBS_LAN_NATIVE_WINDOWS_TEST=1' }
        & cl.exe /nologo /std:c11 /MT /O2 @ownerFlags (Join-Path $project 'pilot\ci_bootstrap\windows-owner.c') /link /OUT:windows-owner.exe
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }

    if ($NativeThin) {
        & cl.exe /nologo /std:c11 /MD /O2 $inc $local (Join-Path $PSScriptRoot 'smoke-load-windows.c') obs-import.lib /link /OUT:smoke-load-windows.exe
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        $compiler = (Get-Item -LiteralPath (Get-Command cl.exe).Source).VersionInfo.FileVersion
        $hostObs = Get-Item -LiteralPath (Join-Path $bin 'obs.dll')
        $record = [ordered]@{cl=$compiler; host_libobs_version=$hostObs.VersionInfo.FileVersion; mode='private-no-fixture';
            sdk=$version; qt_sdk='6.11.1; dynamic imports from OBS installation'; flags=@('/std:c11','/experimental:c11atomics','/MD','/O2','/LD','OBS_LAN_BUNDLED_COMPANION=1','OBS_LAN_WINDOWS_DOCK=1');
            host_libobs_sha256=(Get-FileHash -LiteralPath $hostObs.FullName -Algorithm SHA256).Hash.ToLowerInvariant()}
        $record | ConvertTo-Json -Compress | Set-Content -LiteralPath 'thin-build.json' -Encoding ASCII
    }

    if ($PackageVersion) {
        if ($PackageVersion -notmatch '^[0-9][A-Za-z0-9._-]{0,128}$') { throw 'Invalid package filename version' }
        $dist = Join-Path $project 'dist'
        $payload = Join-Path $lab 'windows-package\obs-studio\plugins\obs-lan-interpreter'
        New-Item -ItemType Directory -Path $dist,$payload -Force | Out-Null
        Copy-Item -LiteralPath $module -Destination $payload -Force
        New-Item -ItemType Directory -Path (Join-Path $payload 'data') -Force | Out-Null
        $zip = Join-Path $dist "obs-lan-interpreter-v$PackageVersion-windows-x64.zip"
        Compress-Archive -LiteralPath (Join-Path $lab 'windows-package\obs-studio') -DestinationPath $zip -Force
        & python -c 'import sys, zipfile; z=zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None; files=[n for n in z.namelist() if not n.endswith(chr(47))]; assert files==[sys.argv[2]], files' $zip 'obs-studio/plugins/obs-lan-interpreter/obs-lan-interpreter.dll'
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & python (Join-Path $project 'scripts\release.py') checksum $zip
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
} finally {
    Pop-Location
}
