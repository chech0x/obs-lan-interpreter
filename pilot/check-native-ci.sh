#!/usr/bin/env bash
# Private validation only: this recipe never creates a release artifact.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "${GITHUB_ACTIONS:-}" == true && "${OBS_LAN_CI_NATIVE_SMOKE:-}" == 1 ]] || {
    echo 'Opt in on a disposable CI runner with OBS_LAN_CI_NATIVE_SMOKE=1.' >&2
    exit 2
}
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || {
    echo 'Requires a native Apple Silicon CI runner.' >&2
    exit 2
}
umask 077
scratch="$(mktemp -d "${RUNNER_TEMP:?}/obs-native-ci.XXXXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT
version='3.12.16'
stamp='20261208'
python_sha='2489be68bae32f9537f3eea1942f975db9dde5d7b75da35e94adca97657e3c90'
archive="$scratch/cpython-arm64.tar.gz"
url="https://github.com/astral-sh/python-build-standalone/releases/download/$stamp/cpython-$version%2B$stamp-aarch64-apple-darwin-install_only.tar.gz"
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --retry 2 --max-time 180 "$url" -o "$archive"
printf '%s  %s\n' "$python_sha" "$archive" | shasum -a 256 -c -
mkdir "$scratch/runtime" "$scratch/wheels"
tar -xzf "$archive" -C "$scratch/runtime"
python="$scratch/runtime/python/bin/python3.12"
lipo "$python" -verify_arch arm64
# Resolve transitive wheels on native CI, record the exact wheels and install offline.
# This is a test input, not a release dependency lock.
grep -v '^imageio-ffmpeg==' pilot/mac-requirements.txt > "$scratch/native-requirements.txt"
specs=(-r "$scratch/native-requirements.txt" certifi==2026.11.20)
if [[ "${OBS_LAN_CI_NATIVE_ARGOS:-0}" == 1 ]]; then
    specs+=(-r pilot/mac-argos-requirements.txt)
fi
"$python" -E -s -B -m pip --isolated download --only-binary=:all: \
    --index-url https://pypi.org/simple --dest "$scratch/wheels" "${specs[@]}"
(cd "$scratch/wheels" && shasum -a 256 ./*.whl | sort)
"$python" -E -s -B -m pip --isolated install --no-index --find-links "$scratch/wheels" \
    --only-binary=:all: "${specs[@]}"
"$python" -E -s -B -m pip --isolated check
"$python" -E -s -B pilot/native_voice.py "$scratch/voice-cache"
if [[ "${OBS_LAN_CI_NATIVE_ARGOS:-0}" == 1 ]]; then
    "$python" -E -s -B pilot/argos_assets.py "$scratch/argos" --cache "$scratch/argos"
    "$python" -E -s -B -c 'import ctranslate2, sacremoses, subword_nmt'
fi
cargo fetch --locked
cargo test --locked --offline
cargo build --locked --offline --release --bin pilot
install -m 755 "${CARGO_TARGET_DIR:-target}/release/pilot" "$scratch/runtime/pilot"
"$python" -E -s -B pilot/test_sse_backpressure.py "$scratch/runtime/pilot"
# Run the complete import and inference smoke only after moving the runtime.
mv "$scratch/runtime" "$scratch/moved runtime"
runtime="$scratch/moved runtime"
python="$runtime/python/bin/python3.12"
"$python" -E -s -B - "$runtime" "$scratch/voice-cache" <<'PY'
from pathlib import Path
import io, platform, sys, wave, importlib.util
from piper_tts import PiperVoice
from pywhispercpp.model import Model
import qrcode, webrtcvad
assert platform.machine() == "arm64" and sys.version_info[:3] == (3, 12, 16)
root = Path(sys.argv[1]).resolve()
assert Path(sys.prefix).resolve().is_relative_to(root)
sys.path.insert(0, str(Path.cwd() / "pilot"))
from native_voice import checked_voice
voice = checked_voice(Path(sys.argv[2]))
assert voice is not None
buffer = io.BytesIO()
with wave.open(buffer, "wb") as audio:
    PiperVoice.load(voice).synthesize_wav("Local interpreter test.", audio)
with wave.open(io.BytesIO(buffer.getvalue())) as audio:
    assert audio.getnframes() > 0 and audio.getnchannels() == 1
assert importlib.util.find_spec("imageio_ffmpeg") is None
from wav_packet import wav_packet
assert wav_packet(buffer.getvalue())["codec"] == "pcm-wav"
print("Relocated private CPython and LJSpeech synthesis OK")
PY
"$python" -E -s -B pilot/test_native_start.py
"$python" -E -s -B pilot/test_native_voice.py
"$python" -E -s -B pilot/test_wav_packet.py
node pilot/test-playback-queue.cjs
"$python" -E -s -B pilot/test_native_argos.py
"$python" -E -s -B pilot/test_argos_overlay.py
"$python" -E -s -B pilot/test_apple_watchdog.py
"$python" -E -s -B pilot/check_apple_watchdog.py "$runtime/pilot"
"$python" -E -s -B pilot/test_native_spawn.py
"$python" -E -s -B pilot/test_verify_native_pkg.py
# Stage Base outside the package, using the same hash pin as first use.
"$python" -E -s -B - "$scratch/whisper-cache" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, "pilot")
from mac_assets import FILES, fetch_one
fetch_one(Path(sys.argv[1]), "ggml-base.bin", FILES["ggml-base.bin"])
PY
# Mutually exclusive jobs: thin bootstrap vs. the existing bundled fallback.
if [[ "${OBS_LAN_CI_NATIVE_THIN_ONLY:-0}" == 1 ]]; then
    sh pilot/ci_bootstrap/test_bootstrap.sh
    "$python" -E -s -B -m unittest discover -s pilot/ci_extracted -p 'test_*.py'
    "$python" -E -s -B pilot/test_thin_handoff.py
    "$python" -E -s -B pilot/ci_bootstrap/test_owner.py
    OBS_LAN_CI_NATIVE_THIN_PKG=1 OBS_LAN_CI_NATIVE_PILOT_BINARY="$runtime/pilot" \
    OBS_LAN_CI_HOST_PYTHON="$python" OBS_LAN_MAC_TEST_ONLY=1 OBS_LAN_MACOS_LIVE_CHECK=0 \
    OBS_LAN_CI_NATIVE_PKG_SMOKE=1 OBS_LAN_CI_NATIVE_VOICE_CACHE="$scratch/voice-cache" \
    OBS_LAN_CI_NATIVE_PKG_E2E=1 OBS_LAN_CI_NATIVE_BASE_WEIGHT="$scratch/whisper-cache/ggml-base.bin" \
        bash obs/package-macos.sh arm64 "${OBS_LAN_NATIVE_ASSET_VERSION:-0.0.1}"
else
    # Assemble, expand and exercise a private package without model weights.
    OBS_LAN_MAC_BUNDLED_RUNTIME="$runtime" OBS_LAN_MAC_TEST_ONLY=1 OBS_LAN_MACOS_LIVE_CHECK=0 \
    OBS_LAN_CI_NATIVE_PKG_SMOKE=1 OBS_LAN_CI_NATIVE_VOICE_CACHE="$scratch/voice-cache" \
    OBS_LAN_CI_NATIVE_PKG_E2E=1 OBS_LAN_CI_NATIVE_BASE_WEIGHT="$scratch/whisper-cache/ggml-base.bin" \
        bash obs/package-macos.sh arm64 "${OBS_LAN_NATIVE_ASSET_VERSION:-0.0.1}"
fi
