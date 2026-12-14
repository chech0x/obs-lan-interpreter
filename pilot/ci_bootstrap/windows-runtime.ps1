# Windows PowerShell 5.1. Invoked as an owned background process, not an OBS UI callback.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$CachePath,
    [Parameter(Mandatory=$true)][string]$StatusPath,
    [switch]$WithArgos
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Set-StrictMode -Version Latest
$engine = if ($WithArgos) { 'argos' } else { 'whisper' }
$base = [IO.Path]::GetFullPath([Environment]::GetFolderPath('LocalApplicationData')).TrimEnd('\')
function Private-Path([string]$Path) {
    if (!( [IO.Path]::IsPathRooted($Path) ) -or $Path.IndexOf(':', 2) -ge 0) { throw 'Expected an absolute private local path' }
    $full = [IO.Path]::GetFullPath($Path)
    if (!$full.StartsWith("$base\", [StringComparison]::OrdinalIgnoreCase)) { throw 'Expected Local AppData scope' }
    for ($at = $full; !$at.Equals($base, [StringComparison]::OrdinalIgnoreCase); $at = [IO.Path]::GetDirectoryName($at)) {
        $existing = Get-Item -LiteralPath $at -Force -ErrorAction SilentlyContinue
        if ($existing -and ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Reparse point in private runtime path' }
    }
    return $full
}
# Use native Windows utilities; never trust a working-directory executable.
$curl = Join-Path $env:SystemRoot 'System32\curl.exe'
$tar = Join-Path $env:SystemRoot 'System32\tar.exe'
$CachePath = Private-Path $CachePath
$StatusPath = Private-Path $StatusPath
if ([IO.Path]::GetExtension($StatusPath) -ne '.json') { throw 'Status path must end with .json' }
if (!(Test-Path -LiteralPath ([IO.Path]::GetDirectoryName($StatusPath)) -PathType Container)) { throw 'Status directory was not created by owner' }
$done = 0
$total = 0
$asset = ''
$stage = $null
$owner = $null
function State([string]$State) {
    $temp = $StatusPath + '.' + [Guid]::NewGuid().ToString('N')
    $status = @{state=$State; completed=$done; total=$total; asset=$asset; engine=$engine} | ConvertTo-Json -Compress
    $backup = $temp + '.old'
    try {
        [IO.File]::WriteAllText($temp, $status, [Text.Encoding]::ASCII)
        # OBS polls this JSON; an open reader can briefly deny replacement on Windows.
        for ($attempt = 0; $attempt -lt 16; $attempt++) {
            try {
                if ([IO.File]::Exists($StatusPath)) {
                    [IO.File]::Replace($temp, $StatusPath, $backup)
                } else { [IO.File]::Move($temp, $StatusPath) }
                return
            } catch {
                $cause = $_.Exception.GetBaseException()
                if ($attempt -eq 15 -or $cause -isnot [IO.IOException] -or
                    ($cause.HResult -band 0xffff) -notin @(32,33)) { throw }
                Start-Sleep -Milliseconds 50
            }
        }
    } finally {
        [IO.File]::Delete($temp)
        [IO.File]::Delete($backup)
    }
}
function Hash-File([string]$Path) {
    $stream = [IO.File]::OpenRead($Path)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','').ToLowerInvariant() }
    finally { $stream.Dispose(); $sha.Dispose() }
}
function Inventory([string]$Path) {
    $lines = [Collections.Generic.List[string]]::new()
    foreach ($file in Get-ChildItem -LiteralPath $Path -Force -Recurse | Sort-Object FullName) {
        if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse point in pinned runtime archive' }
        if (!$file.PSIsContainer -and $file.Name -ne 'payload.sha256') {
            $relative = $file.FullName.Substring($Path.Length + 1).Replace('\','/')
            $lines.Add("$(Hash-File $file.FullName)  $relative")
        }
    }
    return $lines -join "`n"
}
function Valid-Cache([string]$Path) {
    if (!(Test-Path -LiteralPath (Join-Path $Path 'python\python.exe') -PathType Leaf)) { return $false }
    $receipt = Join-Path $Path 'payload.sha256'
    if (!(Test-Path -LiteralPath $receipt -PathType Leaf)) { return $false }
    return (Inventory $Path) -ceq [IO.File]::ReadAllText($receipt)
}
try {
    State 'preparing'
    if (![Environment]::Is64BitProcess -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'Windows x64 only' }
    [IO.Directory]::CreateDirectory($CachePath) | Out-Null
    $owner = [IO.File]::Open((Private-Path (Join-Path $CachePath '.prepare.lock')), 'OpenOrCreate','ReadWrite','None')
    $lockNames = @('windows-x64-wav-runtime.lock')
    if ($WithArgos) { $lockNames += 'windows-x64-argos-extra.lock' }
    $key = ($lockNames | ForEach-Object { Hash-File (Join-Path $PSScriptRoot $_) }) -join ':'
    $digest = [Security.Cryptography.SHA256]::Create()
    $cacheId = [BitConverter]::ToString($digest.ComputeHash([Text.Encoding]::ASCII.GetBytes($key))).Replace('-','').ToLowerInvariant()
    $dest = Private-Path (Join-Path $CachePath "$engine-$cacheId")
    $rows = @()
    $names = @{}
    foreach ($lock in $lockNames) {
        foreach ($line in [IO.File]::ReadAllLines((Join-Path $PSScriptRoot $lock))) {
            if ($line -cnotmatch '^([0-9a-f]{64}) ([A-Za-z0-9._-]+) (https://\S+)$') { throw 'Invalid runtime lock row' }
            $hash,$name,$url = $Matches[1],$Matches[2],$Matches[3]
            if ($names.ContainsKey($name)) { throw 'Duplicate runtime lock member' }; $names[$name] = 1
            $uri = [uri]$url
            if ($uri.Port -ne 443 -or !$uri.IsDefaultPort -or $uri.UserInfo -or $uri.Query -or $uri.Fragment) { throw 'Unexpected upstream URL' }
            if ($rows.Count -eq 0) {
                if ($name -cne 'python-win-amd64.tar.gz' -or $uri.Host -cne 'github.com' -or
                    $uri.AbsolutePath -cne '/astral-sh/python-build-standalone/releases/download/20261208/cpython-3.12.16%2B20261208-x86_64-pc-windows-msvc-install_only.tar.gz') { throw 'Unapproved CPython source' }
            } elseif ($name -cnotmatch '-(?:win_amd64|any)\.whl$' -or $uri.Host -cne 'files.pythonhosted.org' -or !$uri.AbsolutePath.EndsWith("/$name")) { throw 'Unapproved pinned wheel' }
            $rows += [pscustomobject]@{sha=$hash; name=$name; url=$url}
        }
    }
    $total = $rows.Count
    if ($total -lt 2) { throw 'Incomplete runtime lock' }
    if (Test-Path -LiteralPath $dest) {
        State 'verifying'
        if (!(Valid-Cache $dest)) { throw 'Damaged cache; not overwritten' }
        $done = $total
        State 'ready'
        Write-Output (Join-Path $dest 'python\python.exe')
        exit 0
    }
    $stage = Private-Path (Join-Path $CachePath ('.pending-' + [Guid]::NewGuid().ToString('N')))
    $wheels = Join-Path $stage 'wheels'
    $payload = Join-Path $stage 'payload'
    [IO.Directory]::CreateDirectory($wheels) | Out-Null
    [IO.Directory]::CreateDirectory($payload) | Out-Null
    $requirements = @()
    $deadline = [Diagnostics.Stopwatch]::StartNew()
    foreach ($entry in $rows) {
        $asset = $entry.name
        State 'downloading'
        $output = Join-Path $wheels $asset
        $remaining = [Math]::Min(90, 300 - [int]$deadline.Elapsed.TotalSeconds)
        if ($remaining -lt 1) { throw 'Total runtime download timed out' }
        & $curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --connect-timeout 10 --max-time $remaining --max-filesize 536870912 --output $output -- $entry.url
        if ($LASTEXITCODE) { throw "Pinned download failed: $asset" }
        State 'verifying'
        if ((Hash-File $output) -cne $entry.sha) { throw "Pinned download hash mismatch: $asset" }
        $done++
        if ($asset -like '*.whl') { $requirements += "./$asset --hash=sha256:$($entry.sha)" }
    }
    $asset = ''
    State 'installing'
    $runtime = Join-Path $wheels $rows[0].name
    $members = & $tar -tzf $runtime
    if ($LASTEXITCODE -or !$members) { throw 'Invalid pinned CPython archive' }
    foreach ($member in $members) {
        if ($member -notmatch '^python(?:/|$)' -or $member -match '(?:^|/)\.\.(?:/|$)|[:\\]') { throw "Unexpected CPython archive layout: $member" }
    }
    & $tar -xzf $runtime -C $payload
    if ($LASTEXITCODE) { throw 'Failed extracting pinned Python' }
    foreach ($file in Get-ChildItem -LiteralPath $payload -Recurse -Force) {
        if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected CPython reparse point' }
    }
    $python = Join-Path $payload 'python\python.exe'
    $env:PYTHONHOME = ''
    $env:PYTHONPATH = ''
    $env:PIP_CONFIG_FILE = ''
    & $python -E -s -B -c 'import struct, sys; assert sys.version_info[:3] == (3, 12, 16) and struct.calcsize(chr(80)) == 8'
    if ($LASTEXITCODE) { throw 'Incorrect Python runtime' }
    [IO.File]::WriteAllLines((Join-Path $wheels 'pinned.txt'), [string[]]$requirements)
    Push-Location -LiteralPath $wheels
    try {
        & $python -E -s -B -m pip --isolated install --disable-pip-version-check --no-index --no-cache-dir --only-binary=:all --no-warn-script-location --no-deps --no-compile --require-hashes -r pinned.txt | Out-Null
        if ($LASTEXITCODE) { throw 'Offline native wheel installation failed' }
    } finally { Pop-Location }
    $check = & $python -E -s -B -m pip --isolated check
    if ($LASTEXITCODE) { throw ("Native wheel dependency check failed: " + ($check -join '; ')) }
    $imports = 'import certifi,numpy,onnxruntime,pywhispercpp.model,piper_tts,qrcode,PIL,webrtcvad,zeroconf'
    if ($WithArgos) { $imports += ',ctranslate2,sacremoses,subword_nmt' }
    & $python -E -s -B -c $imports
    if ($LASTEXITCODE) { throw 'Native wheel import check failed' }
    [IO.File]::WriteAllText((Join-Path $payload 'payload.sha256'), (Inventory $payload))
    [IO.Directory]::Move($payload, $dest)
    $python = Join-Path $dest 'python\python.exe'
    & $python -E -s -B -c $imports
    if ($LASTEXITCODE -or !(Valid-Cache $dest)) { throw 'Relocated runtime verification failed' }
    State 'ready'
    Write-Output $python
} catch {
    try { State 'error' } catch { }
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 4
} finally {
    if ($owner) { $owner.Dispose() }
    if ($stage) {
        $resolved = Private-Path $stage
        if ([IO.Path]::GetDirectoryName($resolved) -eq $CachePath -and [IO.Path]::GetFileName($resolved) -match '^\.pending-[0-9a-f]{32}$' -and (Test-Path -LiteralPath $resolved)) {
            Remove-Item -LiteralPath $resolved -Recurse -Force
        }
    }
}
