# Piloto para Apple Silicon (M1/M2 y posteriores) Â· v0.0.1

Traduce espaÃ±ol â†’ inglÃ©s, con Whisper y Piper **en el Mac**, y reproduce en el telÃ©fono conectado a la misma red. No requiere Docker ni una API. OBS sigue recibiendo el audio original sin modificarlo. Este piloto es distinto del PKG de captura que no traduce.

## Antes de la sesiÃ³n

1. Usa **macOS 14 Sonoma o posterior**, **OBS Studio 33.1.0-beta1** ARM64 y **Python 3.12 ARM64** ([Python.org](https://www.python.org/downloads/macos/)); el piloto se valida contra esa versiÃ³n de libOBS. Si ya usas Homebrew nativo, puedes instalar Python con `brew install python@3.12`.
2. Baja el artefacto Apple Silicon desde GitHub Actions. Compara la suma SHA-256 del zip con el archivo `.sha256`. Descomprime el zip interior y conserva los archivos juntos.
3. Cierra OBS e instala el `.pkg` desde Finder para tu usuario. Es un piloto no notarizado: si Gatekeeper pregunta, revisa el origen y usa la excepciÃ³n individual de Privacidad y seguridad si estÃ¡ disponible; no desactives Gatekeeper globalmente.
4. Ejecuta `Preparar.command` (o `bash Preparar.command` desde Terminal en esa carpeta). Instala las dependencias de Python y descarga la voz Piper. Hazlo antes del evento. Si quieres dejar el Whisper Base listo antes de abrir OBS, usa `bash Preparar.command --base-only` en vez de `Preparar.command`. Los modelos no se guardan en el ZIP. **Instalar el PKG no baja nada.** Para usar Argos ES â†’ EN, ejecuta **Preparar-Argos.command** despuÃ©s de instalar el plugin y mientras tengas Internet: descarga las ruedas de Python y los 285 MB de Argos 1.9 (reutiliza Base y Piper si ya estÃ¡n). No instala Torch ni Stanza. Luego el mismo piloto ofrece **Motor de traducciÃ³n â†’ Argos** cuando la entrada se fija en EspaÃ±ol y la salida en English. Sin preparar Argos, Whisper sigue disponible.
5. Cierra cualquier OBS abierto y ejecuta `Iniciar.command`. Levanta la radio y abre OBS y un QR. Acepta los permisos de **MicrÃ³fono** de OBS y **Red local** o Firewall para los procesos del piloto si macOS pregunta; habilÃ­talos solo para la red de confianza. La radio escucha en la IP local, puerto TCP 8765. No reenvÃ­es ese puerto al exterior.
6. En OBS: **Ajustes â†’ Audio â†’ 48 kHz**, elige la entrada real. En **Mic/Aux â†’ Filtros** aÃ±ade **LAN Interpreter Capture (lab)**, solo una vez. Habla, deja una pausa y escucha. Elige el modelo Whisper y mira la barra, el porcentaje y los MB en **Filtros**. Si falta el modelo seleccionado, se descarga en segundo plano, incluso antes de que hables. Un archivo ya verificado se carga sin Internet. El filtro permite elegir el idioma de origen y palabras clave separadas por comas; el destino es English.
7. En el iPhone, conÃ©ctate al mismo Wi-Fi, escanea y pulsa **Escuchar**. Si el Wi-Fi no descubre nombres `.local`, usa el enlace IP que imprime Terminal. Si ninguno abre, revisa que la red no aÃ­sle clientes y prueba con una LAN de confianza que sÃ­ permita conectarlos. No muestres ni publiques el QR por error: contiene el acceso a la radio. Para detenerla, cierra OBS o usa Ctrl+C en el Terminal del piloto.

Prueba de aceptaciÃ³n antes del evento: micrÃ³fono real (no archivo), audio original intacto, tres frases completas y estado de Whisper visible en el filtro de OBS. No asumas que CI valida permisos, Wi-Fi ni latencia en tu Mac: los runners validan libOBS, una fuente sintÃ©tica, traducciÃ³n y audio. Parte con Base, que es el predeterminado y el modelo de la prueba nativa. Si te interesa comparar calidad, prueba Small Q5 antes del evento, no durante. No confÃ­es en el piloto como Ãºnico canal hasta terminar la prueba en terreno.

Referencias: [OBS Studio](https://github.com/obsproject/obs-studio/releases/tag/33.1.0-beta1), [privacidad de red local en macOS](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy), [Piper](https://github.com/OHF-Voice/piper1-gpl).

## Mezclas con mÃºsica y modelos opcionales

No pongas RNNoise en la mezcla que sale de OBS; puede alterar la mÃºsica. El piloto descarta audio sin voz en su propia copia antes de Whisper y filtra crÃ©ditos espurios de subtÃ­tulos. Si la mesa permite un envÃ­o de solo voz, esa es la entrada preferida. Una detecciÃ³n de voz no distingue a todos los cantantes o voces de mÃºsica de un orador.

`bash Preparar.command --with-small` agrega Small sin cuantizar; `--with-medium` agrega Medium Q5; `--with-large` agrega Large v3 Q5, experimental para sesiones en vivo. Se ofrecen en OBS aunque aÃºn no estÃ©n descargados; los pesos se verifican antes de activarlos. Para usarlo sin Internet, abre OBS, elige el modelo antes del evento y espera a que el filtro indique **Listo**. Puedes cerrar y volver a abrir sin red: un modelo Ã­ntegro no se descarga de nuevo. Si una descarga falla, el botÃ³n **Reintentar descarga o carga** aparece en el filtro; el modelo anterior sigue traduciendo mientras se descarga el nuevo. El cambio puede pausar brevemente la traducciÃ³n mientras se carga el nuevo modelo para no mantener dos en memoria. En un M2 de 8 GB, comienza por Base o Small Q5; no se midiÃ³ la latencia de Large en el equipo fÃ­sico. Turbo no estÃ¡ incluido porque no fue entrenado para traducir a inglÃ©s.

### Floating radio panel (Apple Silicon thin package)

In OBS, open **Docks → OBS LAN Interpreter**. Drag the panel title bar out to float it. The first enabled, running Interpreter
filter opens it floated once per OBS session, waiting for the main window; if you
close it, reopen it from Docks. **Siempre encima** is optional and applies only
to the detached panel.
The panel follows the existing audio filter and does not start the radio on its own.
The QR and listening link appear only when the current session is ready. By default radio and overlays have no key on the LAN. Select protected access in
the filter if they should require the private link/QR. Runtime control stays authenticated.

The build uses matching Qt headers from the pinned official OBS SDK and links
against the host OBS app's Qt, so the package does not contain Qt. Native CI
tests the extracted bundle against libOBS and real Qt in minimal mode through a
frontend ABI adapter; no OBS desktop/profile is opened and no artifact is
published by that check. A physical Mac smoke may still be needed for the real
OBS menu and window manager.
