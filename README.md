# OBS LAN Interpreter

![OBS LAN Interpreter: interpretación de voz por la red local](docs/images/banner.png)

[![Pruebas nativas](https://github.com/chech0x/obs-lan-interpreter/actions/workflows/native-product-rehearsal.yml/badge.svg)](https://github.com/chech0x/obs-lan-interpreter/actions/workflows/native-product-rehearsal.yml)

## ¿Para qué sirve Interpreter?

El filtro copia una fuente de audio de OBS, transcribe y traduce al inglés en el equipo, y usa Piper para que el público escuche la traducción desde su celular. El audio original de OBS no cambia. Los subtítulos visuales se añaden como Fuentes de navegador.

## 1. Instala el plugin

Descarga el instalador de tu sistema desde [GitHub Releases](https://github.com/chech0x/obs-lan-interpreter/releases) y comprueba su SHA-256 con el archivo de la misma versión. Probado automáticamente con OBS Studio 33.1.0-beta1.

### Windows x64

ZIP terminado en `windows-x64.zip`.

Cierra OBS, extrae el ZIP x64 y copia la carpeta `obs-lan-interpreter` incluida bajo `plugins` a `%ProgramData%\obs-studio\plugins` (normal) o `plugins` dentro del OBS portable. Usa una versión compatible de OBS 33.

### Mac Apple Silicon

PKG terminado en `macos-arm64.pkg`.

Cierra OBS, abre el PKG de tu arquitectura e instala para el usuario actual. El filtro descarga y verifica las dependencias en el primer uso sin exigir que instales Python por separado. Los PKG no están notarizados; comprueba el SHA-256 y, si macOS presenta una advertencia, usa su [revisión individual](https://support.apple.com/102445) solo si confías en la procedencia. No desactives Gatekeeper.

### Mac Intel

PKG terminado en `macos-x86_64.pkg`.

Sigue los mismos [pasos de instalación de macOS](#mac-apple-silicon), pero usa el PKG Intel.

## 2. Configura Interpreter en OBS

En OBS, configura la fuente a **48 kHz** y añade **LAN Interpreter Capture (lab)**. Parte con **Español → English** y **Whisper Base**. El filtro enciende la radio y muestra el progreso; solo la primera preparación necesita internet. Para Argos, pulsa **Preparar Argos ES a EN** y selecciónalo al quedar listo. No requiere Docker ni WSL.

El intérprete funciona localmente después de preparar las dependencias. Consulta [TASKS.md](TASKS.md) para distinguir lo probado en CI de lo pendiente en equipos físicos.

## 3. Escanea el QR desde el celular

Al activar el primer filtro se abre el panel flotante. Si lo cierras, vuelve desde **Paneles → OBS LAN Interpreter**.

Escanea su QR con un celular en la misma LAN.

Radio y overlays sin clave son el valor inicial para una LAN de confianza. Para una red compartida, se puede elegir **Con clave** o **Solo overlays**. No expongas el puerto a internet.

## 4. Escucha la traducción desde el celular

Pulsa **Escuchar**. Si `.local` no abre, usa la dirección IP.

Copia los enlaces del original y la traducción desde las **propiedades del filtro**; agrega cada uno como **Fuente de navegador**, sin marcar archivo local. Véase [configuración de overlays y acceso](docs/captions.md).

## Desarrollo, pruebas y licencia

- [Especificación técnica](SPEC.md) y [tareas pendientes](TASKS.md).
- [Compilación y política de releases](docs/releases.md).
- [Paquete Windows](docs/windows-thin.md) y [paquete Apple Silicon](docs/apple-thin-handoff.md).
- Tests: `cargo fetch --locked` y `cargo test --locked --offline`. En Windows, prueba de captura con `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\obs\test-windows.ps1`.

El código propio se ofrece bajo [GPL v3 o posterior](LICENSE). Consulta [los requisitos para distribuir](docs/licensing.md).
