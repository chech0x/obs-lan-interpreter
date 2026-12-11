# Compilación y releases

El workflow [OBS Plugin CI and Releases](../.github/workflows/releases.yml) se ejecuta en los runners hospedados por GitHub:

| Plataforma | Runner | Artefacto |
| --- | --- | --- |
| Windows x64 | windows-2022 | ZIP |
| macOS Intel | macos-15-intel | PKG x86_64 |
| macOS Apple Silicon (incluye M2) | macos-15 | PKG arm64 |

Esta matriz valida el plugin de captura actualmente implementado con las bibliotecas oficiales de **OBS Studio 33.1.0-beta1**, x64 en Windows, y arm64 o x86_64 en Mac. No declara soporte para otras versiones de OBS. No instala OBS, no incluye Whisper/Piper ni publica audio por LAN todavía. El ZIP y los PKG incluyen solo el plugin; libOBS y sus bibliotecas provienen de la instalación de OBS. Los componentes Rust se compilan y prueban por separado hasta que exista un ejecutable compañero que empaquetar.

## Probar sin publicar

- Un push a una rama ci/... (o a main) y los PR hacia main ejecutan CI. También se puede usar **Actions › OBS Plugin CI and Releases › Run workflow** cuando el workflow ya esté en la rama predeterminada. Los builds manuales generan artefactos para descargar, nunca publican un release.
- Cada runner verifica la descarga de OBS contra SHA-256 antes de usarla, prueba el segmentador, compila con optimización, valida arquitectura y dependencias y carga el filtro mediante libOBS con audio sintético. El trabajo final verifica que estén los tres paquetes y que sus checksums coincidan.

Para preparar una versión exacta sin publicar, usa `workflow_dispatch` con el campo `version`, o sube el candidato a una rama `ci/release/v0.0.1`. Solo se generan artefactos. El artefacto `release-candidate-v0.0.1` aparece al pasar las tres plataformas e incluye `SHA256SUMS.txt`. Antes de publicar consulta las [notas de v0.0.1](release-notes/v0.0.1.md).

## Publicar el piloto de traducción

El PR y los pushes de rama **solo generan artefactos en Actions**. Además del CI de captura, el mismo workflow compila y prueba en un runner Apple Silicon el piloto español → inglés: filtro de OBS, radio, próxima carga de Whisper con descarga dinámica, Argos opcional, Piper y estado del modelo. El artefacto `macos-arm64-on-demand-pilot-v…` contiene el ZIP instalable y su SHA-256. Los Windows/Intel de captura se conservan como artefactos de CI, no se anuncian como traducción funcional.

1. Valida el CI completo en `main` y haz una prueba con micrófono y teléfono reales antes del evento. No confundas el PKG de captura con el ZIP completo del piloto.
2. Antes de habilitar distribución pública, verifica y documenta la licencia del proyecto, dependencias que se redistribuyen y cómo entregar el código fuente correspondiente. Solo tras esa revisión debe existir `LICENSE` y habilitarse `INTERPRETER_PUBLIC_DISTRIBUTION_APPROVED=true` en las variables del repositorio.
3. Crea y sube un tag de prerelease SemVer en un commit de `main`, por ejemplo `v0.0.1-beta.1`. El tag vuelve a ejecutar CI y no publica si el ZIP no contiene el PKG, el servidor, los comandos y los archivos requeridos, o si falla SHA-256.
4. GitHub crea un borrador, comprueba nombres y hashes de los archivos subidos y recién después publica el prerelease. No publiques a mano un borrador incompleto. El piloto usa firma ad hoc y no está notarizado.

## Instalar paquetes de captura de CI

- Descarga el artefacto de captura de tu arquitectura desde [Actions](https://github.com/chech0x/obs-lan-interpreter/actions) y compara su SHA-256 con SHA256SUMS.txt. Cierra OBS antes de instalar.
- **Windows x64:** extrae el ZIP en `%ProgramData%` para terminar en `%ProgramData%\obs-studio\plugins\obs-lan-interpreter\obs-lan-interpreter.dll`. Puede requerir permisos de administrador. No copies el ZIP al directorio binario de OBS.
- **Mac:** abre el PKG de tu arquitectura (arm64 para M1/M2 y otros Apple Silicon, x86_64 para Intel) e instala para el usuario actual. El bundle termina en `~/Library/Application Support/obs-studio/plugins/obs-lan-interpreter.plugin`.
- Reabre OBS. En los filtros de una fuente de audio, busca **LAN Interpreter Capture (lab)**. Eso prueba que se cargó el filtro, no el flujo de traducción.

Apple puede bloquear un PKG no notarizado. En modo inicial se firma ad hoc **el bundle del plugin**, no el PKG: eso no identifica al desarrollador ni sustituye la notarización. Usa los paquetes de prueba solo si confías en su procedencia y comprobaste el SHA-256. No desactives Gatekeeper globalmente; usa el flujo oficial de revisión individual de macOS si aparece y tienes autorización. Para uso normal, prefiere paquetes firmados y notarizados.

## Firma oficial opcional

Cuando estén disponibles los certificados, configura la variable de repositorio `MACOS_OFFICIAL_SIGNING=true` y estos GitHub Secrets. Solo los builds macOS de tags publicados reciben las credenciales; un secreto faltante falla el job en vez de degradar a ad hoc.

- `APPLE_CERTIFICATES_P12_BASE64`: PKCS#12 en base64 con ambas identidades y claves privadas.
- `APPLE_CERTIFICATE_PASSWORD`: contraseña del PKCS#12.
- `APPLE_APPLICATION_IDENTITY` y `APPLE_INSTALLER_IDENTITY`: nombres de las identidades Developer ID Application e Installer.
- `APPLE_NOTARY_KEY_BASE64`: clave privada de API de App Store Connect en base64.
- `APPLE_NOTARY_KEY_ID` y `APPLE_NOTARY_ISSUER_ID`: identificadores de esa clave.

El workflow importa las identidades en un llavero temporal, firma app y paquete, solicita notarización y adjunta/verifica el ticket antes del checksum. La ruta con credenciales se prueba al disponer de certificados autorizados, no con secretos de prueba.

## Validación manual pendiente

- Instalación y carga desde OBS con interfaz gráfica en Windows y en un Mac Intel y Apple Silicon compatibles (incluido M2); comportamiento de Gatekeeper al descargar; desinstalación y coexistencia con una instalación existente.
- Fuente de audio física, permiso de micrófono y continuidad durante una sesión real.
- Cuando estén integrados: traducción, TTS, radio desde un celular en la LAN y latencia de extremo a extremo.

Referencias: [runners de GitHub](https://docs.github.com/en/actions/reference/runners/github-hosted-runners), [plantilla oficial OBS](https://github.com/obsproject/obs-plugintemplate), [rutas de instalación OBS](https://obsproject.com/kb/legacy-plugin-developer-info), [Gatekeeper](https://support.apple.com/102445).
