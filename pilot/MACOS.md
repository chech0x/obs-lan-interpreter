# Piloto para Apple Silicon (M1/M2 y posteriores) · v0.0.1

Traduce español → inglés, con Whisper y Piper **en el Mac**, y reproduce en el teléfono conectado a la misma red. No requiere Docker ni una API. OBS sigue recibiendo el audio original sin modificarlo. Este piloto es distinto del PKG de captura que no traduce.

## Antes de la sesión

1. Usa **macOS 14 Sonoma o posterior**, **OBS Studio 33.1.0-beta1** ARM64 y **Python 3.12 ARM64** ([Python.org](https://www.python.org/downloads/macos/)); el piloto se valida contra esa versión de libOBS. Si ya usas Homebrew nativo, puedes instalar Python con `brew install python@3.12`.
2. Baja el artefacto Apple Silicon desde GitHub Actions. Compara la suma SHA-256 del zip con el archivo `.sha256`. Descomprime el zip interior y conserva los archivos juntos.
3. Cierra OBS e instala el `.pkg` desde Finder para tu usuario. Es un piloto no notarizado: si Gatekeeper pregunta, revisa el origen y usa la excepción individual de Privacidad y seguridad si está disponible; no desactives Gatekeeper globalmente.
4. Ejecuta `Preparar.command` (o `bash Preparar.command` desde Terminal en esa carpeta). Descarga Python wheels y los modelos Base, Small Q5 y Piper. Hazlo antes del evento; después el flujo trabaja offline. Los modelos no se guardan en el ZIP. **Instalar el PKG no baja nada.** Para usar Argos ES → EN, ejecuta **Preparar-Argos.command** después de instalar el plugin y mientras tengas Internet: descarga las ruedas de Python y los 285 MB de Argos 1.9 (reutiliza Base y Piper si ya están). No instala Torch ni Stanza. Luego el mismo piloto arranca sin conexión y ofrece **Motor de traducción → Argos** cuando la entrada se fija en Español y la salida en English. Sin preparar Argos, Whisper sigue disponible.
5. Cierra cualquier OBS abierto y ejecuta `Iniciar.command`. Levanta la radio y abre OBS y un QR. Acepta los permisos de **Micrófono** de OBS y **Red local** o Firewall para los procesos del piloto si macOS pregunta; habilítalos solo para la red de confianza. La radio escucha en la IP local, puerto TCP 8765. No reenvíes ese puerto al exterior.
6. En OBS: **Ajustes → Audio → 48 kHz**, elige la entrada real. En **Mic/Aux → Filtros** añade **LAN Interpreter Capture (lab)**, solo una vez. Habla, deja una pausa y escucha. El filtro permite cambiar Base/Small Q5 o los modelos opcionales instalados, el idioma de origen y palabras clave separadas por comas; el destino es English.
7. En el iPhone, conéctate al mismo Wi-Fi, escanea y pulsa **Escuchar**. Si el Wi-Fi no descubre nombres `.local`, usa el enlace IP que imprime Terminal. Si ninguno abre, revisa que la red no aísle clientes y prueba con una LAN de confianza que sí permita conectarlos. No muestres ni publiques el QR por error: contiene el acceso a la radio. Para detenerla, cierra OBS o usa Ctrl+C en el Terminal del piloto.

Prueba de aceptación antes del evento: micrófono real (no archivo), audio original intacto, tres frases completas y estado de Whisper visible desde el iPhone. No asumas que CI valida permisos, Wi-Fi ni latencia en tu Mac: los runners validan libOBS, una fuente sintética, traducción y audio. Parte con Base, que es el predeterminado y el modelo de la prueba nativa. Si te interesa comparar calidad, prueba Small Q5 antes del evento, no durante. No confíes en el piloto como único canal hasta terminar la prueba en terreno.

Referencias: [OBS Studio](https://github.com/obsproject/obs-studio/releases/tag/33.1.0-beta1), [privacidad de red local en macOS](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy), [Piper](https://github.com/OHF-Voice/piper1-gpl).

## Mezclas con música y modelos opcionales

No pongas RNNoise en la mezcla que sale de OBS; puede alterar la música. El piloto descarta audio sin voz en su propia copia antes de Whisper y filtra créditos espurios de subtítulos. Si la mesa permite un envío de solo voz, esa es la entrada preferida. Una detección de voz no distingue a todos los cantantes o voces de música de un orador.

`bash Preparar.command --with-small` agrega Small sin cuantizar; `--with-medium` agrega Medium Q5; `--with-large` agrega Large v3 Q5, experimental para sesiones en vivo. Se ofrecen en OBS cuando sus pesos están instalados. Para un arranque con menos descargas, `bash Preparar.command --base-only` instala solo Base y Piper. Turbo no está incluido porque no fue entrenado para traducir a inglés.
