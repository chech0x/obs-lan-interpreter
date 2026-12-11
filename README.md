# OBS LAN Interpreter

![OBS LAN Interpreter: interpretación de voz por la red local](docs/images/banner.png)

## ¿Para qué sirve?

Si una charla, un culto o una capacitación es en español y parte del público necesita oírla en inglés, **OBS LAN Interpreter** ofrece un canal de escucha aparte. El operador selecciona una fuente de voz en OBS. El plugin toma una copia de esa señal, transcribe y traduce por frases, y Piper lee la traducción en la radio local. El público se conecta desde el navegador de su celular.

**El audio original que sale de OBS no cambia.** La voz traducida no se añade a la transmisión ni a la grabación. El piloto procesa el audio en el equipo local; la preparación y la primera descarga de modelos sí pueden necesitar Internet.

## 1. Elige el paquete correcto

**Si buscas traducir y escuchar en el celular, no elijas un paquete marcado «solo captura».** Los tres sistemas usan un filtro de OBS, pero todavía no tienen la misma instalación:

| Sistema | Qué puedes hacer hoy | Qué necesitas para partir |
| --- | --- | --- |
| [Mac Apple Silicon](#mac-apple-silicon-m1-m2-y-posteriores) | Traducir español → inglés y escuchar por QR. Whisper se descarga al elegirlo, con progreso en OBS. | **ZIP del piloto completo:** PKG, Python 3.12 ARM64 y los comandos de preparación y arranque incluidos. |
| [Windows x64](#windows-x64) | Traducir y escuchar desde el **piloto de desarrollo** con Whisper para reconocer, Argos opcional para traducir y Piper para generar la voz. | Un entorno de laboratorio con WSL/Docker para Whisper y Python/Piper. El ZIP de captura no instala ese entorno, no abre una radio y no ofrece el flujo de descarga de modelos de Mac. |
| [Mac Intel](#mac-intel) | Cargar el filtro y comprobar **solo captura**. | PKG x86_64. Aún no hay un piloto de traducción, voz y radio validado para Intel. |

El objetivo es dejar el mismo recorrido en los tres: **instalar → abrir OBS → elegir modelo → escanear QR**. Los pasos que siguen describen únicamente lo que se puede hacer hoy.

Los paquetes de captura se preparan para **OBS Studio 33.1.0-beta1** en la arquitectura correspondiente. Consulta [Releases](https://github.com/chech0x/obs-lan-interpreter/releases) para las publicaciones y [Actions](https://github.com/chech0x/obs-lan-interpreter/actions) para los artefactos de prueba. **No descargues el paquete de captura si necesitas la radio lista para probar.**

### Mac Apple Silicon (M1, M2 y posteriores)

1. Usa **macOS 14 o posterior**, **OBS Studio 33.1.0-beta1 ARM64** y **Python 3.12 ARM64**.
2. Descarga el ZIP del piloto Apple Silicon en [Releases](https://github.com/chech0x/obs-lan-interpreter/releases) cuando esté publicado o en el [artefacto de CI del piloto](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48849132778/artifacts/16558441327). Verifica el SHA-256 y descomprime el ZIP. Mantén juntos el PKG y los archivos `.command`.
3. Cierra OBS e instala el PKG. **El instalador no descarga modelos.** Ejecuta `Preparar.command` para instalar las dependencias del piloto y la voz Piper. Si quieres probar Argos, ejecuta también `Preparar-Argos.command` con Internet.
4. Abre `Iniciar.command`: inicia la radio y abre OBS. Permite micrófono y acceso a la red local si macOS lo solicita. El piloto no está notarizado; si macOS lo bloquea, sigue la excepción individual de **Privacidad y seguridad** solo después de verificar el archivo. No desactives Gatekeeper.

Si el artefacto expiró, busca la última ejecución exitosa de la [rama de descarga de modelos en Mac](https://github.com/chech0x/obs-lan-interpreter/actions?query=branch%3Afeat%2Fmacos-model-download). Más detalles en la [guía del piloto Apple Silicon](https://github.com/chech0x/obs-lan-interpreter/blob/3ae2efe25800bf9cd0d87b32cf53e270d95f84af/pilot/MACOS.md).

### Windows x64

- **Para traducir en una prueba:** usa el [piloto local de Windows](https://github.com/chech0x/obs-lan-interpreter/blob/ad8286d08fb5463686f6627ff7b30e8d7ee81451/pilot/README.md). La configuración de laboratorio usa OBS, Rust, WSL con Whisper, Python con Piper y FFmpeg. Sigue esa guía para levantar el servicio y conectar el filtro; el ZIP por sí solo no levanta la radio.
- **Para probar solo captura:** cierra OBS y extrae el ZIP de captura en `%ProgramData%`; el ZIP ya incluye las subcarpetas. Reabre OBS y busca **LAN Interpreter Capture (lab)** en los filtros de una fuente de audio.

### Mac Intel

Cierra OBS e instala el **PKG x86_64 de captura** para tu usuario. Al reabrir OBS, busca **LAN Interpreter Capture (lab)** en los filtros de una fuente de audio. El PKG de captura **no incluye Whisper, Piper ni la radio**. No uses el piloto ARM64 en un Mac Intel.

## 2. Configura la interpretación en OBS

1. En **Ajustes → Audio**, selecciona la entrada y usa **48 kHz**. En el mezclador, abre **Filtros** en la fuente elegida y agrega **LAN Interpreter Capture (lab)** una sola vez.
2. Para la primera prueba, usa **Español** como idioma de origen, **English** de destino y **Whisper Base**. Puedes agregar pistas de reconocimiento separadas por comas, por ejemplo `ENFA, familia`. Son pistas, no sustituciones automáticas.
3. En el piloto Apple Silicon con descarga dinámica, si falta el modelo elegido, espera a que termine la barra de progreso y el filtro indique **Listo**. Prepara los modelos antes del evento; uno ya descargado y verificado se reutiliza sin Internet.
4. Habla en frases cortas y deja una pausa natural. Si la mesa mezcla voz e instrumentos, prefiere un envío de **solo voz** para el intérprete, sin cambiar la mezcla principal. El detector puede descartar pausas y ruido de fondo, pero también puede confundir música con voces.

## 3. Escucha desde el celular

1. Conecta el celular y el computador que corre OBS a la **misma red local**. El computador puede estar por cable y el celular por Wi-Fi.
2. Escanea el **QR de la radio** y pulsa **Escuchar**. Si el enlace `.local` no abre, usa el enlace por IP que muestra el piloto. En Apple Silicon, el enlace IP aparece en Terminal y el puerto habitual es **8765**.
3. En la página, la parte **Traducción** muestra el inglés que se está leyendo y **Original** muestra el texto de origen. El original no es una segunda pista de audio. Usa **A− / A+** para cambiar el tamaño del texto en los pilotos que muestran esos controles.

Si ni el QR ni la IP funcionan, revisa la red local y el firewall. Evita redes de invitados que aíslan los dispositivos. El enlace contiene el acceso a la radio: **no lo publiques ni expongas el puerto a Internet**.

<img src="docs/images/radio-mobile-demo.png" alt="Radio móvil con controles de escucha, Whisper Base, traducción en inglés y texto original en español" width="330">

*Captura de la radio con frases ficticias de demostración.*

## 4. Haz una pasada antes de salir al aire

Desde el micrófono real, di tres frases con pausas. Confirma que la radio las reproduce en orden, que el texto aparece en el celular y que OBS sigue recibiendo el original. Prueba con el Wi-Fi del recinto y mide cuánto tarda desde la pausa hasta que empieza la voz traducida. Las pruebas de CI usan audio sintético: no validan los permisos, el Wi-Fi ni la latencia de tu equipo.

## Desarrollo y publicación

- [Compilación, instaladores y releases](docs/releases.md).
- [Especificación técnica](SPEC.md).
- Pruebas Rust: `cargo test --offline`. Prueba nativa de captura Windows: `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\obs\test-windows.ps1`.

## Licencia

El código propio de Interpreter se ofrece bajo [GPL v3 o posterior](LICENSE) (GPL-3.0-or-later). Consulta el [alcance y los requisitos para distribuir](docs/licensing.md).
