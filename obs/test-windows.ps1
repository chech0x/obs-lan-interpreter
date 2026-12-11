$ErrorActionPreference='Stop'
$project=Split-Path -Parent $PSScriptRoot
$lab=Join-Path $project '.obs-lab'
$version='33.1.0-beta1'
$sourceTop="obs-studio-$version-sources"
$sourceRoot=Join-Path $lab 'source'
$sdk=Join-Path $sourceRoot "$sourceTop\libobs"
if (!(Test-Path -LiteralPath (Join-Path $sdk 'obs.h'))) {
    New-Item -ItemType Directory -Path $sourceRoot -Force | Out-Null
    $archive=Join-Path $lab "OBS-Studio-$version-Sources.tar.gz"
    & curl.exe -fsSL --max-time 90 -o $archive "https://github.com/obsproject/obs-studio/releases/download/$version/OBS-Studio-$version-Sources.tar.gz"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ine '61919cfcc5866bda225aa756ab3f75585a719538f19a1bbd0ccb9b287073d588') { throw 'OBS sources checksum mismatch' }
    & tar.exe -xzf $archive -C $sourceRoot "$sourceTop/libobs"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
$obs=Join-Path $env:ProgramFiles 'obs-studio'
$bin=Join-Path $obs 'bin\64bit'
$labbin=Join-Path $lab 'bin'
New-Item -ItemType Directory -Path $labbin -Force | Out-Null
Copy-Item -Path "$bin\*.dll" -Destination $labbin -Force
$vs=Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\2022\BuildTools\Common7\Tools\Launch-VsDevShell.ps1'
& $vs -Arch amd64 -HostArch amd64 -SkipAutomaticLocation | Out-Null
Set-Location -LiteralPath $labbin
$exports=& dumpbin.exe /exports (Join-Path $labbin 'obs.dll')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$names=$exports | ForEach-Object { if ($_ -match '^\s+\d+\s+[0-9A-Fa-f]+\s+[0-9A-Fa-f]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*$') { $Matches[1] } }
if ('obs_startup' -notin $names -or 'obs_source_output_audio' -notin $names) { throw 'Could not parse exports' }
@('LIBRARY obs.dll','EXPORTS') + $names | Set-Content -Path 'obs-import.def' -Encoding ASCII
& lib.exe /nologo /def:obs-import.def /machine:x64 /out:obs-import.lib
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$inc="/I$sdk"; $local="/I$PSScriptRoot"
& cl.exe /nologo /std:c11 /experimental:c11atomics /MD /O2 /LD $inc $local (Join-Path $PSScriptRoot 'plugin.c') obs-import.lib /link /OUT:lan-capture.dll
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& cl.exe /nologo /std:c11 /MD /O2 $inc $local (Join-Path $PSScriptRoot 'smoke.c') obs-import.lib /link /OUT:smoke-capture.exe
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& .\smoke-capture.exe
exit $LASTEXITCODE
