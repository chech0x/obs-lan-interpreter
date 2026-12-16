# Private Windows CUDA build for Interpreter

The normal Windows package remains CPU-capable without CUDA. An optional native
CUDA build adds Whisper acceleration, not CUDA itself. It is built from the
same Interpreter checkout and included at packaging time; do not copy a
separate extension into an installed OBS. No CUDA binaries are redistributed.
The opt-in artifact is for a local private non-fixture rehearsal, not the
public release, pending packaging and redistribution review.

## Build and package

From the repository root in a Visual Studio 2022 developer PowerShell:

1. Have MSVC with the C++ workload, CMake on PATH, a 64-bit CPython 3.12
   installation with development libraries, and NVIDIA CUDA 12 Toolkit with
   the Visual Studio integration. Set `CUDA_PATH` to the Toolkit installed
   for this build.
2. Download the **source distribution** from
   [PyPI: pywhispercpp 1.5.1](https://pypi.org/project/pywhispercpp/1.5.1/#files).
   The script independently verifies SHA-256
   `5df897e5dd9d9f16804fc937bd85b9f5880a0b29a55f8843585e0e03d76195e5`.
3. In a fresh scratch folder run, replacing the three paths as needed:

   ```powershell
   .\pilot\build-windows-whisper-cuda.ps1 -Source C:\scratch\pywhispercpp-1.5.1.tar.gz -Python C:\Python312\python.exe -Output C:\scratch\interpreter-cuda
   ```

4. Supply the output directory as `--cuda-extension-dir` to
   `pilot/windows_thin_package.py` alongside the normal native build receipt
   and binaries. Pass the same source distribution as `--cuda-source-dist`.
   The ZIP carries the upstream licenses, and its matching source archive
   preserves the original, pinned source distribution. Do not mutate the ZIP. Rehearse the exact ZIP in isolated OBS
   both with and without the CUDA runtime.

The script asks CMake for native SASS on SM 7.5, 8.0, 8.6, 8.9 and 9.0, plus
generic compute 9.0 PTX. It verifies the resulting architecture inventory using
NVIDIA's `cuobjdump` before writing the manifest and checksums. The package
accepts only those exact targets and files. Capability is not an assertion of a
hardware test: compare the OBS log and successful transcription on each device.
Newer GPUs are eligible via PTX only if the installed driver supports
compiling the embedded PTX. Older or unlisted GPUs fall back to CPU; an earlier
Ada-only artifact must not be reused as a generic backend.

At runtime use a compatible NVIDIA driver and matching CUDA 12 runtime
(`cudart64_12.dll`, `cublas64_12.dll`, and `cublasLt64_12.dll`).
The loader checks `OBS_LAN_CUDA_PATH` (Toolkit root), `CUDA_PATH`, versioned
Toolkit variables, then canonical NVIDIA folders under Program Files. It does
not search the working directory or an arbitrary DLL PATH. An unsuccessful
runtime/model initialization is not labeled GPU active. Actual inference must
be proven separately; successful extension import only establishes readiness.

References: [pinned upstream CMake project](https://github.com/absadiki/pywhispercpp/blob/v1.5.1/CMakeLists.txt),
[NVIDIA CUDA Toolkit for Windows](https://docs.nvidia.com/cuda/archive/12.6.0/cuda-installation-guide-microsoft-windows/index.html),
[NVIDIA cubin and PTX compatibility](https://docs.nvidia.com/cuda/archive/12.6.3/ada-compatibility-guide/index.html),
[NVIDIA binary utilities](https://docs.nvidia.com/cuda/cuda-binary-utilities/),
and [CMake CUDA architecture targets](https://cmake.org/cmake/help/latest/prop_tgt/CUDA_ARCHITECTURES.html).
