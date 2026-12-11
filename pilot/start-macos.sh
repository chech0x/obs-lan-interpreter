#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
root="$PWD"
umask 077
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || { echo "Se necesita un Mac Apple Silicon."; exit 2; }
state="${OBS_LAN_MAC_STATE:-$HOME/Library/Application Support/OBS LAN Interpreter}"
models="$state/models"
py="$state/venv/bin/python"
obs="${OBS_LAN_MAC_OBS:-/Applications/OBS.app/Contents/MacOS/OBS}"
plugin="$HOME/Library/Application Support/obs-studio/plugins/obs-lan-interpreter.plugin"
[[ -x "$py" ]] || { echo "Ejecuta Preparar.command primero."; exit 2; }
[[ -x "$obs" && -d "$plugin" && -x "$root/pilot" ]] || { echo "Instala OBS y abre el PKG del piloto primero."; exit 2; }
if pgrep -ix OBS >/dev/null; then echo "Cierra OBS antes de iniciar el piloto y vuelve a correr este comando."; exit 2; fi
"$py" "$root/mac_assets.py" "$models" --check --voice-only
unset OBS_LAN_MAC_ARGOS
if argos="$("$py" "$root/argos_assets.py" "$models" --check 2>/dev/null)"; then
    "$py" -c 'import ctranslate2, sacremoses, subword_nmt'
    export OBS_LAN_MAC_ARGOS="$argos"
fi
ip="${OBS_LAN_RADIO_IP:-}"
if [[ -z "$ip" ]]; then
    iface="$(/sbin/route -n get default 2>/dev/null | awk '/interface:/ {print $2; exit}')"
    [[ -n "$iface" ]] && ip="$(/usr/sbin/ipconfig getifaddr "$iface" || true)"
fi
[[ -n "$ip" ]] || { echo "Conecta el Mac al Wi-Fi del público. Si usas VPN, desconéctala o especifica OBS_LAN_RADIO_IP."; exit 2; }
"$py" -c 'import ipaddress,sys; v=ipaddress.IPv4Address(sys.argv[1]); assert v.is_private and not (v.is_loopback or v.is_unspecified or v.is_link_local)' "$ip"
host="$(/usr/sbin/scutil --get LocalHostName 2>/dev/null || true)"
[[ "$host" =~ ^[A-Za-z0-9-]+$ ]] || { echo "Configura un nombre de red local en Ajustes del Sistema → General → Compartir."; exit 2; }
run="$(mktemp -d "$state/run.XXXXXXXX")"
export OBS_LAN_PILOT=1
export OBS_LAN_PILOT_SETTINGS="$run/settings.json"
export OBS_LAN_PILOT_READY="$run/ready"
export OBS_LAN_PILOT_MODEL_STATE="$run/model.json"
export OBS_LAN_PILOT_KEY="$(/usr/bin/openssl rand -hex 16)"
obs_pid= radio_pid= bonjour_pid=
cleanup(){
    for pid in "$bonjour_pid" "$radio_pid" "$obs_pid"; do
        if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; fi
    done
    wait 2>/dev/null || true
    [[ -f "$run/qr.png" ]] && rm -f "$run/qr.png"
    return 0
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
start="$ip:8765"
"$root/pilot" "$start" "$py" "$root/worker_macos.py" --models "$models" \
    --voice "$models/en_US-lessac-medium.onnx" >"$run/radio.log" 2>&1 &
radio_pid=$!
for i in $(seq 1 100); do
    [[ -s "$OBS_LAN_PILOT_READY" ]] && break
    kill -0 "$radio_pid" 2>/dev/null || { tail -20 "$run/radio.log"; exit 3; }
    sleep .25
done
[[ -s "$OBS_LAN_PILOT_READY" ]] || { echo "La radio no reportó lista; revisa $run/radio.log"; exit 3; }
/usr/bin/dns-sd -R "OBS LAN Interpreter" _http._tcp local 8765 path=/ >"$run/bonjour.log" 2>&1 &
bonjour_pid=$!
local_url="http://$host.local:8765/?key=$OBS_LAN_PILOT_KEY"
ip_url="http://$ip:8765/?key=$OBS_LAN_PILOT_KEY"
"$py" - "$host" "$run/qr.png" <<'PY'
import os,sys,qrcode
host, destination = sys.argv[1:]
qrcode.make(f"http://{host}.local:8765/?key={os.environ['OBS_LAN_PILOT_KEY']}").save(destination)
PY
echo "Radio activa: $local_url"
echo "Si .local no resuelve: $ip_url"
echo "En OBS: audio de 48 kHz → Mic/Aux → Filtros → LAN Interpreter Capture (lab)."
echo "En el celular: mismo Wi-Fi → escanea → Escuchar. Cierra OBS para parar la radio."
if [[ "${OBS_LAN_MAC_NO_QR_WINDOW:-0}" != 1 ]]; then /usr/bin/open "$run/qr.png" || true; fi
(cd "$(dirname "$obs")" && exec "$obs") &
obs_pid=$!
wait "$obs_pid"
obs_pid=
