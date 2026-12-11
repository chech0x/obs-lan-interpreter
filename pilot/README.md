# Piloto local Windows
Integración experimental: el filtro nativo envía PCM mono a 48 kHz al companion Rust por TCP loopback 8766 solo con `OBS_LAN_PILOT=1` en OBS. El companion segmenta, usa el contenedor Whisper Small existente y Piper Lessac local, y publica voz por SSE. Sin cambios en la salida original de OBS. El filtro se recompila para esta prueba; los paquetes publicados todavía no incluyen el piloto.

- El adaptador de laboratorio requiere Windows, WSL, el contenedor `local-whisper-ui` con Whisper Small, Python con Piper, el modelo inglés y FFmpeg. No es una dependencia de la futura distribución; el arranque, empaquetado y cierre coordinados, los perfiles de captura y WebRTC quedan pendientes.
- `cargo run --bin pilot -- 127.0.0.1:8767 RUTA_PYTHON pilot/worker.py --voice MODELO_ONNX`.
- Al usar una IP LAN (solo red de confianza), configurar `OBS_LAN_PILOT_KEY` con 32 caracteres hexadecimales aleatorios y abrir la URL con `?key=VALOR`. El piloto usa HTTP local sin cifrado. Un solo proceso puede poseer la entrada fija de loopback; no ejecuta un servicio en el arranque del sistema. Cerrar el piloto al terminar.
- El filtro sigue pasando el audio aunque el servicio no esté disponible y no lo arranca por su cuenta en esta versión. El nivel de detección por energía y el remuestreo sencillo se usan solo en el laboratorio.

## Verificacion integrada

Con Rust en PATH y los insumos del entorno anterior, ejecuta en Windows:

    powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\pilot\test-local.ps1 -Fixture "C:\ruta\frases-es.m4a" -PiperPython "C:\ruta\venv\Scripts\python.exe" -PiperVoice "C:\ruta\voz-ingles.onnx"

Usa un clip corto en espanol con varias frases. El test abre una fuente de archivo en libOBS, compara las muestras originales, verifica que por SSE lleguen fragmentos reales que FFmpeg pueda decodificar y elimina su copia PCM al terminar. No abre la interfaz de OBS, no instala el plugin de uso habitual y no transmite el clip a la LAN.
