# Licencia y código fuente de OBS LAN Interpreter

El código propio del proyecto se ofrece bajo **GNU General Public License, versión 3 o (a tu elección) cualquier versión posterior** (`GPL-3.0-or-later`). Consulta [LICENSE](../LICENSE). Los componentes de terceros conservan sus propios avisos y licencias. Esta elección no cambia la licencia de OBS ni de OBS LAN Tally.

## Smart Turn (opcional)

- [Pesos de Smart Turn v3.2 CPU](https://huggingface.co/pipecat-ai/smart-turn-v3/blob/f766f81/smart-turn-v3.2-cpu.onnx): BSD-2-Clause; 8.679.182 bytes; SHA-256 `2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f`.
- [Preprocesamiento de Pipecat](https://github.com/pipecat-ai/pipecat/tree/da16dadd8aa757c534ce787c221b02c585f3fef5): BSD-2-Clause, con partes derivadas de Transformers (Apache-2.0). Los textos y avisos se conservan junto al modelo.
- Este modelo corre localmente y es distinto de los pesos de Whisper, las voces de Piper y los pares de idiomas de Argos, que no se agregan al instalador con este cambio.

## Antes de distribuir un instalador

La revisión se hace sobre el **paquete y commit concretos**, no a partir de un paquete de prueba anterior:

1. Identificar todo lo que queda dentro del PKG: filtro, radio Rust, runtime de Python, extensiones, código Python y binario de FFmpeg. Registrar versión, fuente, hash, licencia y avisos de cada elemento, incluidas dependencias transitivas y bibliotecas incluidas en los wheels.
2. Guardar el código fuente correspondiente al filtro y la radio, junto con sus archivos de construcción. Para cada binario redistribuido, revisar y cumplir sus obligaciones de código fuente y avisos. Con FFmpeg, verificar la configuración y el origen exactos del binario, no inferir la licencia a partir del nombre de su wrapper.
3. Revisar por separado cualquier modelo. No incluir pesos de Whisper, voces de Piper ni datos de Argos en este paquete. Lo que se obtenga en el primer uso se descarga y verifica de forma separada, según sus propios términos. El motor Piper no concede derechos sobre las voces; no ofrecer Lessac como opción sin restricciones.
4. Verificar el funcionamiento de un PKG en Apple Silicon y comprobar que su código fuente y sus avisos estén accesibles al destinatario en los términos aplicables. Solo entonces se habilita la distribución en el repositorio.

Referencias de proyectos: [OBS y plugins](https://obsproject.com/forum/threads/forum-resource-and-ip-policy.178569/), [licencias de Piper y modelos](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md), [FFmpeg: licencias](https://ffmpeg.org/legal.html), [Python Build Standalone](https://docs.astral.sh/python-build-standalone/distributions/).

La licencia de este repositorio **no sustituye** la revisión del runtime, los modelos o las dependencias. El workflow sigue bloqueando una publicación mientras no se confirme la revisión.
