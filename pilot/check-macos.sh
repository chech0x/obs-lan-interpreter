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
stop_radio(){
    if [[ -n "$radio_pid" ]]; then
        kill "$radio_pid" 2>/dev/null || true
        wait "$radio_pid" 2>/dev/null || true
        radio_pid=
    fi
}
cleanup(){
    stop_radio
    rm -rf "$tmp"
}
trap cleanup EXIT
export OBS_LAN_MAC_STATE="$tmp/installed"
# Exercise the explicit post-install asset preparation shipped to the user.
export OBS_LAN_MAC_DOWNLOAD_CACHE="$HOME/.cache/obs-lan-interpreter-ci"
bash pilot/prepare-macos.sh --base-only --with-argos
py="$OBS_LAN_MAC_STATE/venv/bin/python"
"$py" pilot/test_speech_gate.py
"$py" pilot/test_mac_translation.py
"$py" pilot/test_mac_model_download.py
"$py" pilot/test-settings.py
"$py" -B pilot/test_native_start.py
"$py" -B pilot/test_native_spawn.py
models="$OBS_LAN_MAC_STATE/models"
export OBS_LAN_MAC_ARGOS="$("$py" pilot/argos_assets.py "$models" --check)"
clang -std=c11 -arch arm64 -O2 -I"$includes" -I"$sdk" -Iobs pilot/feed-obs.c "$libobs" \
    "-Wl,-rpath,$frameworks" -o "$tmp/feed"
ffmpeg="$("$py" -c 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())')"
"$ffmpeg" -nostdin -v error -i pilot/fixtures/synthetic-es.wav -ar 48000 -ac 1 -f f32le "$tmp/input.f32"
export OBS_LAN_PILOT_KEY=01010101010101010101010101010101
export OBS_LAN_PILOT=1
export OBS_LAN_FIXTURE_HTTP_PORT=18765
export OBS_LAN_PILOT_PCM_PORT=18766
target="${CARGO_TARGET_DIR:-target}"
for engine in argos whisper; do
    export OBS_LAN_FIXTURE_ENGINE="$engine"
    export OBS_LAN_PILOT_READY="$tmp/$engine.ready"
    export OBS_LAN_PILOT_MODEL_STATE="$tmp/$engine.model.json"
    export OBS_LAN_FIXTURE_MODEL_UI="$tmp/$engine.ui.json"
    printf '{"state":"downloading","model":"small","active":"base","bytes":60000000,"total":100000000}\n' > "$OBS_LAN_FIXTURE_MODEL_UI"
    export OBS_LAN_PILOT_SETTINGS="$tmp/$engine.settings.json"
    printf '{"source_language":"es","target_language":"en","whisper_model":"base","keywords":"","translation_engine":"%s"}\n' \
        "$engine" > "$OBS_LAN_PILOT_SETTINGS"
    "$target/release/pilot" "127.0.0.1:$OBS_LAN_FIXTURE_HTTP_PORT" "$py" "$here/pilot/worker_macos.py" --default-model base \
        --models "$models" --voice "$models/en_US-lessac-medium.onnx" >"$tmp/$engine.radio.log" 2>&1 &
    radio_pid=$!
    for i in $(seq 1 100); do
        [[ -s "$OBS_LAN_PILOT_READY" ]] && break
        kill -0 "$radio_pid" 2>/dev/null || { cat "$tmp/$engine.radio.log"; exit 3; }
        sleep .2
    done
    [[ -s "$OBS_LAN_PILOT_READY" ]] || { cat "$tmp/$engine.radio.log"; exit 3; }
    "$py" pilot/check_macos.py "$tmp/feed" "$tmp/input.f32" "$plugin" "$resources" "$ffmpeg" ||
        { cat "$tmp/$engine.radio.log"; exit 3; }
    stop_radio
    OBS_LAN_FIXTURE_HTTP_PORT=$((OBS_LAN_FIXTURE_HTTP_PORT+2))
    OBS_LAN_PILOT_PCM_PORT=$((OBS_LAN_PILOT_PCM_PORT+2))
done
