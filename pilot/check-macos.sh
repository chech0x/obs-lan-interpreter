#!/usr/bin/env bash
set -euo pipefail
plugin="$1"
resources="$2"
libobs="$3"
includes="$4"
sdk="$5"
frameworks="$6"
here="$(cd "$(dirname "$0")/.." && pwd)"
cd "$here"
tmp="$(mktemp -d)"
radio_pid=
cleanup(){
    if [[ -n "$radio_pid" ]]; then kill "$radio_pid" 2>/dev/null || true; wait "$radio_pid" 2>/dev/null || true; fi
    rm -rf "$tmp"
}
trap cleanup EXIT
python3.12 -m venv "$tmp/venv"
py="$tmp/venv/bin/python"
"$py" -m pip install --only-binary=:all: --disable-pip-version-check -r pilot/mac-requirements.txt
"$py" pilot/test_speech_gate.py
"$py" pilot/mac_assets.py "$HOME/.cache/obs-lan-interpreter-ci" --base-only
models="$HOME/.cache/obs-lan-interpreter-ci"
clang -std=c11 -arch arm64 -O2 -I"$includes" -I"$sdk" -Iobs pilot/feed-obs.c "$libobs" \
    "-Wl,-rpath,$frameworks" -o "$tmp/feed"
ffmpeg="$("$py" -c 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())')"
"$ffmpeg" -nostdin -v error -i pilot/fixtures/synthetic-es.wav -ar 48000 -ac 1 -f f32le "$tmp/input.f32"
export OBS_LAN_PILOT_PCM_PORT=18766
export OBS_LAN_PILOT_READY="$tmp/ready"
export OBS_LAN_PILOT_SETTINGS="$tmp/settings.json"
export OBS_LAN_PILOT_KEY=01010101010101010101010101010101
printf '%s\n' '{"source_language":"es","target_language":"en","whisper_model":"base","keywords":""}' > "$OBS_LAN_PILOT_SETTINGS"
target="${CARGO_TARGET_DIR:-target}"
"$target/release/pilot" 127.0.0.1:18765 "$py" "$here/pilot/worker_macos.py" --default-model base \
    --models "$models" --voice "$models/en_US-lessac-medium.onnx" >"$tmp/radio.log" 2>&1 &
radio_pid=$!
for i in $(seq 1 100); do
    [[ -s "$OBS_LAN_PILOT_READY" ]] && break
    kill -0 "$radio_pid" 2>/dev/null || { cat "$tmp/radio.log"; exit 3; }
    sleep .2
done
[[ -s "$OBS_LAN_PILOT_READY" ]] || { cat "$tmp/radio.log"; exit 3; }
OBS_LAN_PILOT=1 "$py" pilot/check_macos.py "$tmp/feed" "$tmp/input.f32" "$plugin" "$resources" "$ffmpeg" ||
    { cat "$tmp/radio.log"; exit 3; }
