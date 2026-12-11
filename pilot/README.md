# Piloto local Windows
Integración experimental: el filtro nativo envía PCM mono a 48 kHz al companion Rust por TCP loopback 8766 solo con `OBS_LAN_PILOT=1` en OBS. El companion segmenta, usa el contenedor Whisper existente y Piper Lessac local, y publica voz por SSE. Sin cambios en la salida original de OBS. El filtro se recompila para esta prueba; los paquetes publicados todavía no incluyen el piloto.

- El adaptador de laboratorio requiere Windows, WSL, el contenedor `local-whisper-ui` con Whisper multilingüe, Python con Piper, el modelo inglés y FFmpeg. No es una dependencia de la futura distribución; el arranque, empaquetado y cierre coordinados, los perfiles de captura y WebRTC quedan pendientes.
- `cargo run --bin pilot -- 127.0.0.1:8767 RUTA_PYTHON pilot/worker.py --voice MODELO_ONNX`.
- Al usar una IP LAN (solo red de confianza), configurar `OBS_LAN_PILOT_KEY` con 32 caracteres hexadecimales aleatorios y abrir la URL con `?key=VALOR`. El piloto usa HTTP local sin cifrado. Un solo proceso puede poseer la entrada fija de loopback; no ejecuta un servicio en el arranque del sistema. Cerrar el piloto al terminar.
- El filtro sigue pasando el audio aunque el servicio no está disponible y no lo arranca por su cuenta en esta versión. El nivel de detección por energía y el remuestreo sencillo se usan solo en el laboratorio.

## Propiedades del filtro y radio

En **Mic/Aux → Filtros → LAN Interpreter Capture (lab)** se eligen el idioma de origen, el destino, el tamaño de Whisper y las palabras clave (por ejemplo, `ENFA, familia`). Las palabras son pistas de reconocimiento, no sustituciones. El destino predeterminado es inglés; usa la traducción nativa de Whisper y Piper Lessac. Tiny, Base, Small, Medium y Large v3 son multilingües. Cambiar de modelo aplica desde el siguiente segmento; la primera carga puede descargar pesos. Turbo no traduce.

Para usar las propiedades en el piloto Windows, inicia OBS y el servidor con las mismas rutas absolutas privadas para `OBS_LAN_PILOT_SETTINGS` (JSON de configuración) y `OBS_LAN_PILOT_READY` (latido local), en una carpeta escribible. Usa una sola instancia y un solo filtro. El indicador verde requiere filtro habilitado y latido reciente del servidor con Whisper/Piper inicializado. No comprueba el firewall del oyente ni la calidad de una traducción; puedes pulsarlo para refrescarlo.

Español como destino se habilita si ambos procesos heredan `OBS_LAN_PILOT_ES_VOICE` (ONNX de Piper para español con su JSON lateral) y `OBS_LAN_PILOT_ES_MODEL` (modelo multilingüe ya instalado en Ollama local, por ejemplo `llama3.1:8b`). Para orígenes no ingleses el piloto usa inglés como idioma intermedio; no hay fallback a la nube. La escucha y ambas transcripciones permanecen en la radio de la LAN; el original se muestra como texto, no como pista.

Debajo del contador, la radio muestra qué modelo Whisper confirmó el motor, si está cargando o si falló. La luz del filtro indica disponibilidad del servicio, no el modelo cargado.

La radio muestra **Traducción** y **Original** en dos paneles de alto contraste. Los botones **A− / A+** cambian el tamaño de ambos textos y lo recuerdan en cada navegador.

## Verificación integrada

Con Rust en PATH y los insumos del entorno anterior, ejecuta en Windows:

    powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\pilot\test-local.ps1 -Fixture "C:\ruta\frases-es.m4a" -PiperPython "C:\ruta\venv\Scripts\python.exe" -PiperVoice "C:\ruta\voz-ingles.onnx"

Usa un clip corto en espanol con varias frases. El test abre una fuente de archivo en libOBS, compara las muestras originales, verifica que por SSE lleguen fragmentos reales que FFmpeg pueda decodificar y elimina su copia PCM al terminar. No abre la interfaz de OBS, no instala el plugin de uso habitual y no transmite el clip a la LAN.

## Panel flotante de Windows

Con la radio del piloto en ejecución, instala `qrcode[pil]` en el entorno Python del laboratorio y usa su `pythonw.exe` para abrir el panel `pilot/panel.py --address IP_DE_AQUAMAN`. Debe heredar la misma variable privada `OBS_LAN_PILOT_KEY` que el servicio. El panel corre en su propia ventana y puede quedarse encima de OBS; no se añade a la salida del video. El QR apunta a la dirección `.local` con el acceso de escucha, por lo que solo conviene compartirlo con la audiencia de la radio. El estado consulta el servicio, no el audio.

## Detección de voz opcional en Windows

Instala webrtcvad-wheels==2.0.14.post1 en el entorno Piper y configura OBS_LAN_PILOT_VAD=1 al iniciar el servicio de radio (no es necesario reiniciar OBS). La detección atenúa zumbido grave solo para decidir si un tramo es voz. No cambia el audio original. Cuando no se detecta voz, no se invoca Whisper. La música con voces puede pasar; prioriza una pista de solo voz de la mesa.

## Modelo Turbo y cola de audio

La opción Large v3 Turbo + Small reconoce con Large v3 Turbo y traduce a inglés con Small, ambos locales. Turbo por sí solo no se usa para traducir. Aumenta memoria ocupada respecto a un motor único, no se activa por defecto. La prueba de Windows acepta -Model large-v3-turbo para verificar ambos modelos por SSE y que el inglés no repita el original.

El navegador reproduce en orden y espera el fin de cada segmento antes de empezar el siguiente. Si se acumulan seis segmentos en espera, se descartan nuevos paquetes mientras se recupera la reproducción. El botón Pausar o Detener sí interrumpe intencionalmente el audio actual.

## Prueba de Argos en las propiedades de Windows

Con un Python local que tenga ctranslate2, sacremoses y subword-nmt, comparte OBS_LAN_ARGOS_PYTHON (ruta a su python.exe) y OBS_LAN_ARGOS_ASSETS (carpeta local es→en de Argos que contiene metadata.json, bpe.model y model/) con el OBS portátil y el servicio. En las propiedades, elige Motor de traducción → Argos, Español e English. Whisper procesa audio una sola vez; Argos traduce la transcripción y Piper la lee. Volver a Whisper no requiere reiniciar. Este ensayo no cambia el piloto Mac.
