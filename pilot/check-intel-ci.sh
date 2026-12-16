#!/usr/bin/env bash
# No installer, uploads, artifacts, Apple credentials or live OBS.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "${GITHUB_ACTIONS:-}" == true && "${OBS_LAN_CI_NATIVE_SMOKE:-}" == 1 &&
   "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 ]] || exit 2
[[ "$(/usr/sbin/sysctl -in sysctl.proc_translated 2>/dev/null || true)" != 1 ]] || exit 2
[[ "$(rustc -vV | sed -n 's/^host: //p')" == x86_64-apple-darwin ]]
umask 077
scratch="$(mktemp -d "${RUNNER_TEMP:?}/obs-intel-ci.XXXXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT
source pilot/ci_bootstrap/bootstrap_lib.sh
sh pilot/ci_bootstrap/test_intel_bootstrap.sh
mkdir "$scratch/builder"
wheel="$(bash pilot/build-intel-whisper.sh "$scratch/builder")"
wheel_sha="$(sha_of "$wheel")"
printf 'Exact native Intel scratch wheel SHA256: %s\n' "$wheel_sha"
# A private driver exercises the actual package-local bootstrap contract before
# package creation. The extracted PKG does not consume any driver wheel path.
mkdir -p "$scratch/bootstrap/intel-wheel"
cp pilot/ci_bootstrap/{bootstrap_lib.sh,runtime-bootstrap.sh,x86_64-wav-runtime.lock} "$scratch/bootstrap/"
cp "$wheel" "$scratch/bootstrap/intel-wheel/"
printf '%s  %s\n' "$wheel_sha" "${wheel##*/}" > "$scratch/bootstrap/intel-wheel/wheel.sha256"
driver="$(sh "$scratch/bootstrap/runtime-bootstrap.sh" "$scratch/driver")"
"$driver" -E -s -B - <<'PY'
from inspect import signature
import platform
from pywhispercpp.model import Model
assert platform.machine() == "x86_64"
assert "extract_probability" in signature(Model.transcribe).parameters
PY
"$driver" -E -s -B pilot/test_mac_translation.py
"$driver" -E -s -B pilot/test_apple_watchdog.py
"$driver" -E -s -B pilot/test_native_spawn.py
"$driver" -E -s -B pilot/test_verify_native_pkg.py
"$driver" -E -s -B pilot/test_thin_handoff.py
"$driver" -E -s -B pilot/test_intel_wheel_receipt.py
"$driver" -E -s -B -m unittest discover -s pilot/ci_extracted -p 'test_*.py'
# The integration introduces pinned serde dependencies. Populate only the lock
# before offline compilation and source vendoring; never resolve new versions.
cargo fetch --locked
cargo build --locked --offline --release --bin pilot
"$driver" -E -s -B pilot/test_captions_transport.py "$PWD/target/release/pilot"
"$driver" -E -s -B pilot/test_sse_backpressure.py "$PWD/target/release/pilot"
lipo target/release/pilot -verify_arch x86_64
# Scratch validator inputs only. Actual Intel cold HOME starts empty.
mkdir "$scratch/voice-argument" "$scratch/whisper-argument"
touch "$scratch/whisper-argument/ggml-base.bin"
OBS_LAN_CI_NATIVE_THIN_PKG=1 OBS_LAN_CI_NATIVE_PILOT_BINARY="$PWD/target/release/pilot" \
OBS_LAN_CI_HOST_PYTHON="$driver" OBS_LAN_MAC_TEST_ONLY=1 OBS_LAN_MACOS_LIVE_CHECK=0 \
OBS_LAN_CI_NATIVE_PKG_SMOKE=1 OBS_LAN_CI_NATIVE_PKG_E2E=1 \
OBS_LAN_CI_THIN_SOURCE_RECEIPT=1 OBS_LAN_CI_INTEL_BUILD_DIR="$scratch/builder" \
OBS_LAN_CI_NATIVE_THIN_ARGOS=1 OBS_LAN_CI_NATIVE_VOICE_CACHE="$scratch/voice-argument" \
OBS_LAN_CI_NATIVE_BASE_WEIGHT="$scratch/whisper-argument/ggml-base.bin" \
    bash obs/package-macos.sh x86_64 "${OBS_LAN_NATIVE_ASSET_VERSION:-0.0.1}"
