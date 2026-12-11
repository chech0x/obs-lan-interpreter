![OBS LAN Interpreter: interpretación de voz por la red local](docs/images/banner.png)

# OBS LAN Interpreter

<img src="docs/images/avatar.png" alt="Icono de OBS LAN Interpreter" width="104" align="right">

Prototipo local de traducción simultánea. El filtro copia audio de una fuente de OBS sin modificar la salida original. La radio de traducción no se emite por OBS. Diseño, hitos y límites en SPEC.md.

[![OBS Plugin CI and Releases](https://github.com/chech0x/obs-lan-interpreter/actions/workflows/releases.yml/badge.svg)](https://github.com/chech0x/obs-lan-interpreter/actions/workflows/releases.yml)

**Descarga e instalación (Windows x64, macOS Intel y Apple Silicon):** [Releases](https://github.com/chech0x/obs-lan-interpreter/releases) · [Guía de instalación y publicación](docs/releases.md).

## Estado

- Windows: segmentador de frases en Rust y prueba de integración del filtro nativo con una fuente sintética estéreo en libobs 33.1.0-beta1. No usa micrófono ni abre OBS.
- La prueba verifica el orden básico de captura, todas las muestras copiadas, la continuidad del original incluso con la cola llena y la recuperación al volver a leer.
- Pendientes: captura desde interfaz física, IPC, motor de voz y traducción, radio LAN y compilación en macOS.

## Pruebas

- Con Rust estable: `cargo test --offline`.
- En Windows x64, con Visual Studio 2022 Build Tools para C++ y OBS 33.1.0-beta1 en la ruta estándar: `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\obs\test-windows.ps1`.
- La prueba nativa usa una copia de las bibliotecas de OBS bajo `.obs-lab`; no escribe en OBS ni en sus escenas o perfiles. Si faltan los encabezados, los descarga del release oficial y comprueba su SHA-256.
