param(
    [Parameter(Mandatory=$true)][string]$Fixture,
    [Parameter(Mandatory=$true)][string]$PiperPython,
    [Parameter(Mandatory=$true)][string]$PiperVoice,
    [ValidateSet("small","large-v3-turbo")][string]$Model="small",
    [ValidateSet("whisper","argos")][string]$Engine="whisper"
)
$ErrorActionPreference='Stop'
# Use a separate ingress so the live LAN pilot need not stop.
$env:OBS_LAN_PILOT_PCM_PORT='18766'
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
    & $PiperPython (Join-Path $PSScriptRoot 'test-settings.py')
    if($LASTEXITCODE -ne 0){throw 'Speech settings tests failed'}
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
$env:OBS_LAN_PILOT_READY=Join-Path $run 'ready'
$env:OBS_LAN_PILOT_SETTINGS=Join-Path $run 'settings.json'
$env:OBS_LAN_FIXTURE_MODEL=$Model
$env:OBS_LAN_FIXTURE_ENGINE=$Engine
@{source_language='es';target_language='en';whisper_model=$Model;translation_engine=$Engine;keywords='ENFA, familia'} | ConvertTo-Json -Compress | Set-Content -LiteralPath $env:OBS_LAN_PILOT_SETTINGS -Encoding ASCII
try{
    & ffmpeg.exe -nostdin -v error -i $Fixture -ac 1 -ar 48000 -f f32le $pcm
    if($LASTEXITCODE -ne 0){throw 'Fixture conversion failed'}
    $worker=Join-Path $PSScriptRoot 'worker.py'
    $target=if($env:CARGO_TARGET_DIR){$env:CARGO_TARGET_DIR}else{Join-Path $project 'target'}
    $pilot=Join-Path $target 'release\pilot.exe'
    $proc=Start-Process -FilePath $pilot -ArgumentList @('127.0.0.1:8767',('"{0}"' -f $PiperPython),('"{0}"' -f $worker),'--voice',('"{0}"' -f $PiperVoice)) -WorkingDirectory $bin -RedirectStandardOutput $out -RedirectStandardError $err -WindowStyle Hidden -PassThru
    for($i=0;$i -lt 80;$i++){
        Start-Sleep -Milliseconds 250
        $proc.Refresh()
        if($proc.HasExited -or (Select-String -LiteralPath $err -SimpleMatch 'Whisper/Piper ready' -Quiet)){break}
    }
    if(!(Select-String -LiteralPath $err -SimpleMatch 'Whisper/Piper ready' -Quiet)){throw 'Worker not ready; see pilot stderr.log'}
    for($i=0;$i -lt 15 -and !(Test-Path -LiteralPath $env:OBS_LAN_PILOT_READY);$i++){Start-Sleep -Milliseconds 200}
    $stamp=[long](Get-Content -LiteralPath $env:OBS_LAN_PILOT_READY -Raw)
    if([Math]::Abs([DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-$stamp) -gt 3){throw 'Radio heartbeat is stale'}
    & $PiperPython (Join-Path $PSScriptRoot 'verify-windows.py') $bin $pcm
    if($LASTEXITCODE -ne 0){throw 'End-to-end pilot test failed'}
} finally {
    if($proc -and !$proc.HasExited){Stop-Process -Id $proc.Id -ErrorAction SilentlyContinue}
    if(Test-Path -LiteralPath $pcm){Remove-Item -LiteralPath $pcm -ErrorAction SilentlyContinue}
}
