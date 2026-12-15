# Cómo cambiar y probar OBS LAN Interpreter

## Primero la prueba

1. Escribe una prueba del comportamiento observable: con una entrada y un estado inicial, qué resultado, transición o error se espera.
2. Ejecútala **sin el cambio de producción**. Para un bug, deja reproducido el fallo original. Guarda en el PR el comando y la aserción que falla, o el commit que permite repetirlo. No cuenta un fallo solo porque falte una dependencia, un import o un runner.
3. Haz el cambio mínimo, comprueba que esa prueba pasa y ejecuta las regresiones relevantes. Si refactorizas sin cambiar comportamiento, conserva los tests que establecen la línea base antes y después.
4. Si cambian recursos, UI o motores, conserva las funciones existentes y repite la prueba contra los artefactos extraídos de Windows x64, Mac Intel y Mac Apple Silicon. Una exclusividad real se declara con su motivo en el [registro compartido](docs/feature-packaging-contract.md).

## Qué se puede sustituir

- **No sustituir el objeto, método ni función bajo prueba.** No parchear sus métodos privados para producir el resultado esperado ni saltarse su constructor para inyectarle el comportamiento que se pretende verificar.
- Un doble puede representar una dependencia: el archivo que escribe lento, el motor CTranslate2, APIs del navegador, reloj, red o subproceso. La prueba conserva la lógica de producción y afirma lo que sale del límite público. Para dependencias costosas, sumar al menos una integración real que verifique su contrato.
- Nombrar lo que de verdad se probó. Una trama WAV sintética confirma el transporte, no que Argos tradujo ni que Piper habló. Un estado CUDA fabricado confirma el texto en pantalla, no el uso de GPU. Un árbol de archivos de prueba confirma el validador, no la instalación de un ZIP o PKG.
- No aprobar una prueba porque corrió con `skip`. Indicar la plataforma, el artefacto y el entorno que siguen pendientes.

## Capas y comandos

| Capa | Punto de entrada | Qué permite afirmar |
|---|---|---|
| Unitarias | `cargo test --locked`, `python -B pilot/test_transcript_recording.py`, `python -B pilot/test_mac_translation.py` | Comportamiento del código real; dependencias simuladas donde corresponda. |
| Navegador unitario | `node pilot/test-playback-queue.cjs`, `node pilot/test-caption-browser.cjs` | Reconexión y render lógico de scripts reales con APIs controladas. |
| Navegador real | `node pilot/test-caption-chromium.cjs /ruta/al/chromium` | Composición de Chromium y subtítulos con SSE local; no Safari en un iPhone. |
| Transporte del binario | `python -B pilot/test_captions_transport.py /ruta/a/pilot` | HTTP/SSE y entrada PCM del binario real; el worker de habla es una dependencia de prueba. |
| Producto nativo | Workflow Full native product rehearsal | Carga y ensayo de los paquetes extraídos en su propio sistema. El uso real de GPU exige hardware compatible y evidencia del backend efectivo. |
