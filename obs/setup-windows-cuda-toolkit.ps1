param([Parameter(Mandatory=$true)][string]$DownloadDirectory)
$ErrorActionPreference = 'Stop'
$nvcc = Join-Path $env:ProgramFiles 'NVIDIA GPU Computing Toolkit/CUDA/v12.6/bin/nvcc.exe'
if ((Test-Path -LiteralPath $nvcc) -and ((& $nvcc --version) -match '\bV12\.6\.68\b')) { return }
$filename = 'cuda_12.6.1_560.94_windows.exe'
$installer = Join-Path (Resolve-Path -LiteralPath $DownloadDirectory).ProviderPath $filename
# Published NVIDIA checksum plus publisher signature before running any installer.
$url = 'https://developer.download.nvidia.com/compute/cuda/12.6.1/local_installers/' + $filename
& curl.exe --fail --silent --show-error --proto '=https' --retry 3 --max-time 600 --output $installer $url
if ($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $installer -Algorithm MD5).Hash -ine '63e44204efe2964b63f5888d9337bf75') {
    throw 'NVIDIA CUDA installer download or checksum failed'
}
$signature = Get-AuthenticodeSignature -FilePath $installer
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '(?i)(^|,\s*)CN=NVIDIA Corporation(,|$)') {
    throw 'CUDA installer is not signed by NVIDIA'
}
$parts = @('-s','-n','nvcc_12.6','cudart_12.6','cuobjdump_12.6','thrust_12.6',
           'cublas_12.6','cublas_dev_12.6','visual_studio_integration_12.6')
$process = Start-Process -FilePath $installer -ArgumentList $parts -WindowStyle Hidden -Wait -PassThru
if ($process.ExitCode -ne 0 -or !(Test-Path -LiteralPath $nvcc) -or !((& $nvcc --version) -match '\bV12\.6\.68\b')) {
    throw 'CUDA Toolkit 12.6 Update 1 provisioning failed'
}
