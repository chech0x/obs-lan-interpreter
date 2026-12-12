# OBS LAN Interpreter

![OBS LAN Interpreter: interpretación de voz por la red local](docs/images/banner.png)

El filtro copia una fuente de audio de OBS, transcribe y traduce al inglés en el equipo, y usa Piper para que el público escuche la traducción desde su celular. El audio original de OBS no cambia. Los subtítulos visuales se añaden como Fuentes de navegador.

| Sistema | Alcance actual |
|---|---|
| Windows x64 | Paquete privado: arranque desde el filtro, Whisper/Piper, Argos opcional, panel flotante, dos overlays y filtro de habla. Probado con audio sintético; consultar pendientes de la nueva versión en OBS real. |
| Mac Apple Silicon | PKG privado entregado: panel flotante, radio con Argos y overlays verificados en runner ARM64. Falta probar con micrófono y celular. |
| Mac Intel | Panel flotante, radio con Argos y overlays verificados en el PKG de prueba x86_64. Entrega privada en preparación; falta prueba física. |

Son paquetes de prueba. [TASKS.md](TASKS.md) separa lo probado, lo entregado y la aceptación manual.

## Windows: primera puesta en marcha

1. Cierra OBS, extrae el ZIP x64 y copia la carpeta `obs-lan-interpreter` incluida bajo `plugins` a `%ProgramData%\obs-studio\plugins` (normal) o `plugins` dentro del OBS portable. Usa una versión compatible de OBS 33.
2. En OBS, configura la fuente a **48 kHz** y añade **LAN Interpreter Capture (lab)**. Parte con **Español → English** y **Whisper Base**. El filtro enciende la radio y muestra el progreso; solo la primera preparación necesita internet. Para Argos, pulsa **Preparar Argos ES a EN** y selecciónalo al quedar listo. No requiere Docker ni WSL.
3. Al activar el primer filtro se abre el panel flotante. Si lo cierras, vuelve desde **Paneles → OBS LAN Interpreter**. Escanea su QR con un celular en la misma LAN y pulsa **Escuchar**. Si `.local` no abre, usa la dirección IP.
4. Copia los enlaces del original y la traducción desde las **propiedades del filtro**; agrega cada uno como **Fuente de navegador**, sin marcar archivo local. Véase [configuración de overlays y acceso](docs/captions.md).

Radio y overlays sin clave son el valor inicial para una LAN de confianza. Para una red compartida, se puede elegir **Con clave** o **Solo overlays**. No expongas el puerto a internet.

## macOS y desarrollo

El PKG de prueba para Apple Silicon se instala con OBS cerrado. El filtro obtiene y comprueba las dependencias en el primer uso sin exigir Python por separado. No está notarizado. No uses ese paquete en un Mac Intel ni desactives protecciones del sistema.

- [Especificación técnica](SPEC.md) y [tareas pendientes](TASKS.md).
- [Compilación y política de releases](docs/releases.md).
- [Paquete Windows](docs/windows-thin.md) y [paquete Apple Silicon](docs/apple-thin-handoff.md).
- Tests: `cargo fetch --locked` y `cargo test --locked --offline`. En Windows, prueba de captura con `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\obs\test-windows.ps1`.

## Licencia

El código propio se ofrece bajo [GPL v3 o posterior](LICENSE). Consulta [los requisitos para distribuir](docs/licensing.md).
