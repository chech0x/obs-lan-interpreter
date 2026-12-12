$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$source=Join-Path $PSScriptRoot 'windows-runtime.ps1'
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($source,[ref]$tokens,[ref]$errors)
if($errors){throw 'Cannot parse Windows bootstrap'}
$state=$ast.Find({param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -ceq 'State'},$true)
if(!$state){throw 'Bootstrap has no State function'}
. ([scriptblock]::Create($state.Extent.Text))
Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Threading;
public static class ReleaseWriterTest {
    public static void WhenContended(IDisposable handle, ManualResetEventSlim started) {
        Thread t = new Thread(() => {
            started.Set();
            Thread.Sleep(220);
            handle.Dispose();
        });
        t.IsBackground = true;
        t.Start();
    }
}
'@
$root=[IO.Path]::Combine([IO.Path]::GetTempPath(),('obs-state-test-'+[Guid]::NewGuid().ToString('N')))
[IO.Directory]::CreateDirectory($root)|Out-Null
$StatusPath=Join-Path $root 'runtime.json'
$done=0; $total=20; $asset='wheel'; $engine='whisper'
$reader=$null
try {
    State 'preparing'
    $reader=[IO.File]::Open($StatusPath,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    $signal=[Threading.ManualResetEventSlim]::new()
    [ReleaseWriterTest]::WhenContended($reader,$signal)
    if(!$signal.Wait(3000)){throw 'Reader did not start'}
    $done=1
    State 'verifying'
    $record=Get-Content -LiteralPath $StatusPath -Raw | ConvertFrom-Json
    if($record.state -cne 'verifying' -or $record.completed -ne 1){throw 'Expected complete updated JSON'}
    $reader=[IO.File]::Open($StatusPath,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    $errorCode=0
    try { State 'ready' } catch { $errorCode=$_.Exception.GetBaseException().HResult -band 0xffff }
    $reader.Dispose()
    if($errorCode -notin @(32,33)){throw "Expected a bounded sharing failure, got $errorCode"}
    $record=Get-Content -LiteralPath $StatusPath -Raw | ConvertFrom-Json
    if($record.state -cne 'verifying'){throw 'A failed update must preserve the prior JSON'}
    if(@(Get-ChildItem -LiteralPath $root -Force).Count -ne 1){throw 'State update leaked scratch files'}
    Write-Output 'PASS: transient reader, bounded persistent contention, intact JSON and clean temp files.'
} finally {
    if($reader){$reader.Dispose()}
    Get-ChildItem -LiteralPath $root -File -Force | ForEach-Object { [IO.File]::Delete($_.FullName) }
    [IO.Directory]::Delete($root)
}