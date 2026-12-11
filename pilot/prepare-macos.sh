#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || { echo "Se necesita macOS Apple Silicon y Terminal nativo (sin Rosetta)."; exit 2; }
state="${OBS_LAN_MAC_STATE:-$HOME/Library/Application Support/OBS LAN Interpreter}"
py="${OBS_LAN_MAC_PYTHON:-}"
if [[ -z "$py" && -x /opt/homebrew/bin/python3.12 ]]; then py=/opt/homebrew/bin/python3.12; fi
if [[ -z "$py" && -x /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12 ]]; then py=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12; fi
if [[ -z "$py" ]]; then py="$(command -v python3.12 || true)"; fi
[[ -n "$py" ]] || { echo "Instala Python 3.12 ARM64 desde python.org, o usa brew install python@3.12 si ya tienes Homebrew."; exit 2; }
"$py" -c 'import platform,sys; assert platform.machine()=="arm64" and sys.version_info[:2]==(3,12)'
argos=0
options=()
option_count=0
for value in "$@"; do
    if [[ "$value" == --with-argos ]]; then argos=1; else options+=("$value"); option_count=$((option_count+1)); fi
done
mkdir -p "$state/models"
"$py" -m venv "$state/venv"
local_py="$state/venv/bin/python"
"$local_py" -m pip install --only-binary=:all: --disable-pip-version-check -r mac-requirements.txt
cache="${OBS_LAN_MAC_DOWNLOAD_CACHE:-$state/models}"
if [[ "$cache" == "$state/models" ]]; then
    if (( option_count > 0 )); then "$local_py" mac_assets.py "$cache" "${options[@]}"; else "$local_py" mac_assets.py "$cache" --voice-only; fi
else
    # CI can reuse downloaded Base/Piper weights without storing a venv.
    "$local_py" mac_assets.py "$cache" --base-only
    cp "$cache/ggml-base.bin" "$cache/en_US-lessac-medium.onnx" "$cache/en_US-lessac-medium.onnx.json" "$state/models/"
fi
if (( argos )); then
    "$local_py" -m pip install --only-binary=:all: --disable-pip-version-check -r mac-argos-requirements.txt
    "$local_py" argos_assets.py "$state/models" --cache "${OBS_LAN_MAC_DOWNLOAD_CACHE:-$state/downloads}"
    "$local_py" -c 'import ctranslate2, sacremoses, subword_nmt; print("Argos ES -> EN está instalado.")'
fi
"$local_py" -c 'from piper_tts import PiperVoice; from pywhispercpp.model import Model; import imageio_ffmpeg; print("Whisper, Piper y el codificador están instalados.")'
echo "Preparación local completa. OBS solo descargará un modelo Whisper si falta o está dañado."
