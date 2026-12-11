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
mkdir -p "$state"
"$py" -m venv "$state/venv"
"$state/venv/bin/python" -m pip install --only-binary=:all: --disable-pip-version-check -r mac-requirements.txt
"$state/venv/bin/python" mac_assets.py "$state/models" "$@"
"$state/venv/bin/python" -c 'from piper_tts import PiperVoice; from pywhispercpp.model import Model; import imageio_ffmpeg; print("Whisper, Piper y el codificador están instalados.")'
echo "Preparación local completa."
