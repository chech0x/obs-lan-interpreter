#!/usr/bin/env bash
# Scratch only: build the Intel CPU/Metal wheel from the exact upstream sdist.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "${GITHUB_ACTIONS:-}" == true && "${OBS_LAN_CI_NATIVE_SMOKE:-}" == 1 &&
   "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 ]] || exit 2
[[ "$(/usr/sbin/sysctl -in sysctl.proc_translated 2>/dev/null || true)" != 1 ]] || exit 2
umask 077
scratch="${1:?private scratch required}"
source pilot/ci_bootstrap/bootstrap_lib.sh
download() {
    curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 10 --max-time 120 --max-filesize 536870912 "$2" >"$3"
    verify_file "$1" "$3" || { echo "Digest mismatch for $3" >&2; exit 3; }
}
mkdir "$scratch/build-tools" "$scratch/build-cpython" "$scratch/wheels" "$scratch/home"
lock=pilot/ci_bootstrap/x86_64-wav-runtime.lock
validate_lock "$lock" x86_64
read -r sha file url <"$lock"
download "$sha" "$url" "$scratch/$file"
tar -tzf "$scratch/$file" >"$scratch/archive-catalog"
verify_tar_paths "$scratch/archive-catalog"
tar -xzf "$scratch/$file" -C "$scratch/build-cpython"
py="$scratch/build-cpython/python/bin/python3.12"
lipo "$py" -verify_arch x86_64

while read -r sha file url; do
    [[ "$sha" =~ ^[0-9a-f]{64}$ && "$file" =~ ^[A-Za-z0-9._+-]+\.whl$ &&
       "$url" == https://files.pythonhosted.org/packages/*/"$file" ]] || exit 2
    download "$sha" "$url" "$scratch/build-tools/$file"
    printf './%s --hash=sha256:%s\n' "$file" "$sha"
done <pilot/ci_bootstrap/x86_64-whisper-build.lock >"$scratch/build-tools/pinned.txt"
(cd "$scratch/build-tools"
 "$py" -E -s -B -m pip --isolated install --no-index --no-deps --no-cache-dir --no-compile \
    --only-binary=:all: --require-hashes -r pinned.txt >&2)

sdist="$scratch/pywhispercpp-1.5.1.tar.gz"
download 5df897e5dd9d9f16804fc937bd85b9f5880a0b29a55f8843585e0e03d76195e5 \
    https://files.pythonhosted.org/packages/9f/35/610787a277e177e6b7983277a35a2969c0876b46c0d889bc6a0c4b4ac4a7/pywhispercpp-1.5.1.tar.gz \
    "$sdist"
# Upstream setup.py forwards environment variables into CMake. Keep all job
# tokens and user/private environment out of the build and diagnostics.
(cd "$scratch"
 env -i PATH="$scratch/build-cpython/python/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
    HOME="$scratch/home" LANG=C LC_ALL=C \
    SETUPTOOLS_SCM_PRETEND_VERSION=1.5.1 MACOSX_DEPLOYMENT_TARGET=14.0 \
    ARCHFLAGS="-arch x86_64" CMAKE_GENERATOR="Unix Makefiles" CMAKE_BUILD_PARALLEL_LEVEL=4 \
    CMAKE_ARGS="-DBUILD_SHARED_LIBS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DGGML_NATIVE=OFF -DGGML_METAL=ON -DGGML_OPENMP=OFF -DGGML_CCACHE=OFF -DGGML_BACKEND_DL=OFF -DWHISPER_COREML=OFF -DGGML_AVX2=OFF -DGGML_FMA=OFF -DGGML_F16C=OFF -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=OFF -DWHISPER_BUILD_SERVER=OFF" \
    "$py" -E -s -B -m pip --isolated wheel --no-index --no-deps --no-build-isolation --no-cache-dir \
    --wheel-dir "$scratch/wheels" "$sdist" >&2)
wheel="$scratch/wheels/pywhispercpp-1.5.1-cp312-cp312-macosx_14_0_x86_64.whl"
[[ -f "$wheel" ]]
"$py" -E -s -B - "$wheel" "$scratch" <<'PY'
from pathlib import Path
import subprocess, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as archive:
    native = [n for n in archive.namelist() if n.endswith((".dylib", ".so"))]
    assert len(native) == 1 and native[0].startswith("_pywhispercpp"), native
    out = Path(sys.argv[2]) / "intel-native-extension"
    out.write_bytes(archive.read(native[0]))
    arch = subprocess.check_output(["lipo", "-archs", out], text=True).strip()
    assert arch == "x86_64", arch
    deps = subprocess.check_output(["otool", "-L", out], text=True).splitlines()[1:]
    assert deps and all(line.strip().startswith(("/usr/lib/", "/System/Library/")) for line in deps), deps
    assert any("/Metal.framework/" in line for line in deps), "Intel wheel did not link Metal"
    build = {
        "architecture": arch,
        "clang": subprocess.check_output(["xcrun", "clang", "--version"], text=True),
        "sdk": subprocess.check_output(["xcrun", "--show-sdk-version"], text=True).strip(),
        "load_commands": subprocess.check_output(["otool", "-l", out], text=True),
        "dynamic_dependencies": [line.strip().split()[0] for line in deps],
    }
    import json
    (Path(sys.argv[2]) / "intel-build-info.json").write_text(json.dumps(build, sort_keys=True, indent=2)+"\n")
PY
printf '%s\n' "$wheel"
