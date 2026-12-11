![OBS LAN Interpreter: interpretación de voz por la red local](docs/images/banner.png)

# OBS LAN Interpreter

<img src="docs/images/avatar.png" alt="Icono de OBS LAN Interpreter" width="104" align="right">

Prototipo local de traducción simultánea. El filtro copia audio de una fuente de OBS sin modificar la salida original. La radio de traducción no se emite por OBS. Diseño, hitos y límites en SPEC.md.

## Estado

- Windows: segmentador de frases en Rust y prueba de integración del filtro nativo con una fuente sintética estéreo en libobs 33.1.0-beta1. No usa micrófono ni abre OBS.
- La prueba verifica el orden básico de captura, todas las muestras copiadas, la continuidad del original incluso con la cola llena y la recuperación al volver a leer.
- Pendientes: captura desde interfaz física, IPC, motor de voz y traducción, radio LAN y compilación en macOS.

## Pruebas

- Con Rust estable: `cargo test --offline`.
- En Windows x64, con Visual Studio 2022 Build Tools para C++ y OBS 33.1.0-beta1 en la ruta estándar: `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\obs\test-windows.ps1`.
- La prueba nativa usa una copia de las bibliotecas de OBS bajo `.obs-lab`; no escribe en OBS ni en sus escenas o perfiles. Si faltan los encabezados, los descarga del release oficial y comprueba su SHA-256.

## Requisitos por sistema operativo

Estos requisitos distinguen el filtro que ya se compiló, la demo local de desarrollo y el futuro intérprete en vivo. El CI valida el filtro con **OBS Studio 33.1.0-beta1**; no declara compatibilidad con otras versiones de OBS.

| Equipo | Para instalar el filtro de captura | Qué se verificó |
| --- | --- | --- |
| Windows x64 | Windows de 64 bits, OBS Studio **33.1.0-beta1 x64** instalado y permisos para instalar el filtro en `%ProgramData%\obs-studio\plugins`. Paquete: ZIP x64. | Windows 11 en AQUAMAN y Windows x64 en GitHub Actions. Windows 10 no se probó para este paquete. |
| macOS Intel | Mac Intel **x86_64**, OBS Studio **33.1.0-beta1 Intel** instalado y el `.pkg` Intel. El binario del filtro se compila con mínimo **macOS 13**; usa una versión que también cumpla los requisitos de OBS. | Compilación y carga con libOBS en runner Intel de macOS 15. Falta la instalación gráfica en un Mac físico. |
| macOS Apple Silicon | Mac **arm64** (M1, M2 o posterior), OBS Studio **33.1.0-beta1 Apple Silicon** instalado y el `.pkg` ARM64. El binario del filtro se compila con mínimo **macOS 13**; usa una versión que también cumpla los requisitos de OBS. OBS y el filtro deben correr en la misma arquitectura. | Compilación y carga con libOBS en runner ARM64 de macOS 15. Falta la instalación gráfica en un Mac físico. |

- **Al instalar el filtro:** no necesitas Python, Rust, Whisper ni Piper como dependencias separadas. Los `.pkg` de prueba no están notarizados; no desactives Gatekeeper globalmente. Los paquetes no incluyen ni instalan OBS.
- **Al compilar o probar el código:** Rust estable para el núcleo; Visual Studio 2022 Build Tools con carga de C++ y Windows SDK para la prueba nativa en Windows; Xcode/Command Line Tools en Mac. Los scripts de CI descargan y verifican los insumos de OBS.
- **Al levantar la demo de paquetes:** es una prueba aislada que se ejecutó en Windows x64 con Python **3.12** y `zeroconf` en un entorno de prueba. No es parte del ZIP del filtro y no hay un servidor de demo para macOS validado. OBS no es necesario para correr esa demo.
- **Al escuchar:** desde iPhone, Android, Windows o Mac basta un navegador actualizado con EventSource y Web Audio y conexión al mismo Wi-Fi/LAN. No instales OBS, Python ni ninguna app en el equipo oyente. Los permisos de red y cómo probar por nombre o IP están abajo.
- **Para la futura radio en vivo:** todavía no están fijados los requisitos de CPU/GPU, memoria y almacenamiento para modelos locales y concurrencia. Whisper y Piper se probaron por separado, no como parte de los paquetes actuales.

Consulta la [versión de OBS probada](https://github.com/obsproject/obs-studio/releases/tag/33.1.0-beta1) y la [matriz de empaquetado del proyecto](https://github.com/chech0x/obs-lan-interpreter/pull/1).

## Red local y descubrimiento mDNS

El núcleo está escrito en **Rust** y el filtro de OBS usa un adaptador pequeño en **C**. **Python solo se usó en la demo temporal** que reproduce un MP3 en bucle. No es un requisito del filtro ni de la radio definitiva, que aún no viene en los paquetes de captura.

mDNS/Bonjour resuelve nombres `.local` y DNS-SD anuncia servicios en la LAN. La demo anuncia `OBS LAN Interpreter demo` (`_http._tcp`) en `obs-lan-interpreter.local`. **UDP 5353** es para descubrir; **TCP 8765** es para abrir el reproductor de la demo. Los puertos de la radio definitiva se documentarán cuando existan.

### Windows: permitir el acceso a la radio

1. Conecta el equipo a un Wi-Fi o Ethernet de confianza. En **Configuración → Red e Internet → Wi-Fi/Ethernet → Propiedades**, verifica que el perfil sea **Privado**. No hagas privada una red pública o de invitados.
2. Si aparece el aviso del firewall, verifica que corresponda al programa recién iniciado y permite **solo Redes privadas**. En la demo es el `python.exe` de su entorno local; la radio definitiva tendrá su propio ejecutable y no requerirá autorizar Python.
3. Si antes lo bloqueaste, abre **Seguridad de Windows → Firewall y protección de red → Permitir una aplicación a través del firewall → Cambiar configuración**. Habilita solo el ejecutable correcto para el perfil **Privado**. Si administras reglas avanzadas, limita la entrada HTTP al programa, TCP `8765` y la **subred local**. Si tu política bloquea multicast, permite UDP `5353` solo al componente de mDNS en el perfil privado. No desactives el firewall ni redirijas puertos en el router. Retira la excepción de Python cuando dejes de usar la demo. [Guía de Microsoft](https://support.microsoft.com/en-us/windows/security/firewall/risks-of-allowing-apps-through-windows-firewall).

### macOS: permitir el acceso a la radio

1. Usa la misma LAN que los oyentes. Si macOS pide permiso de red local, autoriza solo la app que estás probando. Si lo rechazaste, revisa **Configuración del Sistema → Privacidad y seguridad → Red local**, si aparece en tu versión. En pruebas desde consola macOS puede atribuir el acceso al programa que lanzó el proceso. [Permisos de red local y Bonjour (Apple)](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy).
2. El permiso de red local y el firewall son distintos. Si el firewall está activo y la conexión entrante se bloquea, revisa **Configuración del Sistema → Red → Firewall → Opciones** y permite conexiones entrantes solo para la app de la radio. No hace falta desactivar el firewall. La firma y la notarización del instalador son un tema aparte. [Firewall de macOS (Apple)](https://support.apple.com/guide/security/firewall-security-in-macos-seca0e83763f/web).

### Validar desde otro equipo de la misma LAN

1. Abre `http://obs-lan-interpreter.local:8765/` y toca **Escuchar demo**.
2. Si no abre, prueba `http://<IP-LAN-DEL-SERVIDOR>:8765/`, usando la IPv4 del equipo que sirve el audio. Si por IP funciona, revisa mDNS y multicast. Si tampoco abre por IP, revisa que el servidor esté activo y enlazado a la interfaz LAN, que el firewall permita TCP `8765` y que la red no aísle a sus clientes. Las redes de invitados y las VLAN pueden separar equipos aunque ambos tengan Internet.
3. Desde otro Mac, ejecuta `dns-sd -B _http._tcp local.` para buscar el anuncio, o `dns-sd -L "OBS LAN Interpreter demo" _http._tcp local.` para comprobar el nombre y puerto. Pulsa **Ctrl+C** para salir. Detectarlo solamente en el equipo servidor no prueba que alcance a los otros equipos del Wi-Fi.
