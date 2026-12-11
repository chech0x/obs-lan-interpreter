param(
    [Parameter(Mandatory=$true)][string]$Fixture,
    [Parameter(Mandatory=$true)][string]$PiperPython,
    [Parameter(Mandatory=$true)][string]$PiperVoice
)
$ErrorActionPreference='Stop'
$Fixture=(Resolve-Path -LiteralPath $Fixture).Path
$PiperPython=(Resolve-Path -LiteralPath $PiperPython).Path
$PiperVoice=(Resolve-Path -LiteralPath $PiperVoice).Path
$project=Split-Path -Parent $PSScriptRoot
# The native host check builds its own staged libraries and the worker-capable plugin.
$oldPilot=$env:OBS_LAN_PILOT
Remove-Item Env:OBS_LAN_PILOT -ErrorAction SilentlyContinue
try {
    & powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File (Join-Path $project 'obs\test-windows.ps1')
    if($LASTEXITCODE -ne 0){throw 'Native regression test failed'}
} finally {
    if($null -ne $oldPilot){$env:OBS_LAN_PILOT=$oldPilot}
}
$lab=Join-Path $project '.obs-lab'
$bin=Join-Path $lab 'bin'
$sdk=Join-Path $lab 'source\obs-studio-33.1.0-beta1-sources\libobs'
$vs=Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\2022\BuildTools\Common7\Tools\Launch-VsDevShell.ps1'
& $vs -Arch amd64 -HostArch amd64 -SkipAutomaticLocation | Out-Null
Push-Location -LiteralPath $project
try {
    cargo test --offline
    if($LASTEXITCODE -ne 0){throw 'Rust tests failed'}
    cargo build --offline --release --bin pilot
    if($LASTEXITCODE -ne 0){throw 'Rust build failed'}
} finally {Pop-Location}
Push-Location -LiteralPath $bin
try {
    & cl.exe /nologo /std:c11 /MD /O2 "/I$sdk" "/I$project\obs" (Join-Path $PSScriptRoot 'feed-obs.c') obs-import.lib /link /OUT:feed-obs.exe
    if($LASTEXITCODE -ne 0){throw 'Fixture host build failed'}
} finally {Pop-Location}
$run=Join-Path $lab ('pilot-run-'+[guid]::NewGuid().ToString('n'))
New-Item -ItemType Directory -Path $run | Out-Null
$pcm=Join-Path $run 'input.f32'
$out=Join-Path $run 'stdout.log'
$err=Join-Path $run 'stderr.log'
$proc=$null
try{
    & ffmpeg.exe -nostdin -v error -i $Fixture -ac 1 -ar 48000 -f f32le $pcm
    if($LASTEXITCODE -ne 0){throw 'Fixture conversion failed'}
    $worker=Join-Path $PSScriptRoot 'worker.py'
    $pilot=Join-Path $project 'target\release\pilot.exe'
    $proc=Start-Process -FilePath $pilot -ArgumentList @('127.0.0.1:8767',('"{0}"' -f $PiperPython),('"{0}"' -f $worker),'--voice',('"{0}"' -f $PiperVoice)) -WorkingDirectory $bin -RedirectStandardOutput $out -RedirectStandardError $err -WindowStyle Hidden -PassThru
    for($i=0;$i -lt 80;$i++){
        Start-Sleep -Milliseconds 250
        $proc.Refresh()
        if($proc.HasExited -or (Select-String -LiteralPath $err -SimpleMatch 'Whisper/Piper ready' -Quiet)){break}
    }
    if(!(Select-String -LiteralPath $err -SimpleMatch 'Whisper/Piper ready' -Quiet)){throw 'Worker not ready; see pilot stderr.log'}
    & $PiperPython (Join-Path $PSScriptRoot 'verify-windows.py') $bin $pcm
    if($LASTEXITCODE -ne 0){throw 'End-to-end pilot test failed'}
} finally {
    if($proc -and !$proc.HasExited){Stop-Process -Id $proc.Id -ErrorAction SilentlyContinue}
    if(Test-Path -LiteralPath $pcm){Remove-Item -LiteralPath $pcm -ErrorAction SilentlyContinue}
}