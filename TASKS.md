# TASKS: Implementación y validación pendiente

Corte: 12 de diciembre de 2026, 00:46 Chile. Requisitos y criterios: [SPEC.md](SPEC.md).

## Prioridades nuevas · 14 de diciembre de 2026

- [ ] **P1 · Completar el selector de Whisper en Windows x64, macOS Apple Silicon y macOS Intel.** Preparar un catálogo versionado con los pesos publicados por [OpenAI](https://github.com/openai/whisper#available-models-and-languages) en el formato de [whisper.cpp](https://github.com/ggml-org/whisper.cpp/blob/master/models/README.md). Usar el [repositorio de modelos GGML](https://huggingface.co/ggerganov/whisper.cpp/tree/main) como origen de los binarios. Incluir Tiny, Base, Small y Medium (multilingües y `.en`), Large v1/v2/v3 y Large v3 Turbo. No duplicar los alias `large` y `turbo`. Checho indicó conservar los dos cuantizados visibles en su instalación; el código empaquetado v0.0.4 contiene tres entradas Q5 (Small, Medium experimental y Large v3). Confirmar cuáles se ven en cada build y no quitar ninguno sin acordarlo.
  - Agrupar multilingües, solo inglés y cuantizados; mostrar tamaño real y compatibilidad. Turbo puede transcribir para Argos, pero no debe aparecer como compatible con traducción directa por Whisper. Los `.en` son solo para audio en inglés.
  - Generar un manifiesto revisado con versión, tamaño y SHA-256. No alimentar la interfaz con cualquier archivo de la lista remota. Mantener el selector usable sin Internet y validar descargas en segundo plano, cancelación, integridad, caché y carga en cada arquitectura.
- [ ] **P2 · Proponer “Herramientas → OBS LAN Interpreter → Configuración general”.** Mover al nivel del plugin la selección/descarga del modelo, su estado y un botón con ícono de carpeta que abra la biblioteca de modelos en Finder o Explorador. Identificar el modelo activo y no ofrecer borrado automático. Proponer controles de inicio y detención de un único servidor, con estado visible y cierre al salir de OBS. Mantener en el filtro el idioma de esa fuente y las opciones propias del audio (por ejemplo palabras clave o detección de voz); definir cuáles quedan por fuente. Conservar los ajustes actuales al migrar y evitar un reinicio silencioso durante una transmisión.
- [ ] **Diseño asociado a P2 · Varios filtros en distintas fuentes.** Propuesta inicial: un servidor y una fuente activa elegida explícitamente. Los filtros extra quedan visibles pero en espera; no iniciar otro servidor, duplicar modelos ni mezclar audios. Si se necesita combinar micrófonos, recomendar la mezcla desde la mesa o una fuente dedicada. Definir cambio de fuente, eliminación de la activa, cambios de escena y recuperación, conservando las URLs de radio y overlays. Validar la propuesta antes de implementar.

- [ ] **Tarea extra · Adoptar el formato de instalación de OBS 33 en Windows (Interpreter y Tally).** Auditar el ZIP, los instaladores y el README contra la [guía oficial para desarrolladores](https://obsproject.com/kb/legacy-plugin-developer-info). En instalación normal, usar `%ProgramData%\obs-studio\plugins\<plugin>\<plugin>.dll`, con `data\` al lado; en portable, usar `<OBS>\plugins\<plugin>\` con la misma estructura. No usar `Program Files\obs-studio\obs-plugins\64bit` ni el subdirectorio legacy `bin\64bit` en instalaciones nuevas de OBS 33.
  - Probar instalación limpia y actualización desde cada ubicación antigua: una sola copia cargada, sin indicador Legacy en OBS 33, recursos del plugin disponibles y ajustes intactos. Retirar solo archivos antiguos propios después de confirmar la copia nueva y contemplar reversión. Si OBS 32 sigue soportado en Windows, verificar y documentar su ruta por separado antes de quitarla. En macOS no hay cambio de ruta anunciado; para Linux la guía aún no da una ruta nueva.


### Regla permanente de paridad de Interpreter

Toda función de usuario que se agregue a macOS debe llegar a Windows en el mismo cambio, y viceversa. Compartir el filtro, los ajustes, su comportamiento y las pruebas; separar solo las integraciones del sistema que lo requieran, como Metal/CUDA, permisos y empaquetado. No ocultar una capacidad común solo por la plataforma; si hay una limitación real, explicarla en la interfaz y dejarla explícita en la matriz.

- [ ] **Paridad de release, empezando por Silero.** Reconciliar la opción, el modelo ONNX y el estado del filtro en Windows x64, macOS Apple Silicon y macOS Intel. Probar cada ZIP/PKG extraído del mismo commit: el interruptor aparece, conserva el ajuste y, con audio de prueba, deja pasar voz y rechaza ruido cuando está activo sin tocar el audio original. Hacer que una diferencia de funciones comunes bloquee el release; no basta con compilar o cargar el módulo.

- [ ] **Contrato y empaquetado por feature.** Un solo registro exige alcance por capacidad y motivo de cada exclusividad. El ZIP y los PKG seleccionan los mismos recursos compartidos y el validador de cada paquete rechaza archivos ausentes o pesos alterados. CI verifica ambos interruptores en OBS, no solo la carga. Pendiente: validar la matriz nativa Windows/Mac Apple Silicon/Mac Intel, confirmar uso efectivo de CPU/Metal/CUDA en los destinos que correspondan y probar Silero/Smart Turn activados con audio real. El ZIP estándar incluye el backend CUDA verificado sin redistribuir el Toolkit ni su controlador.

- [x] **Pruebas · Separar implementación y dependencias.** El grabador ejecuta su escritura real con una dependencia de disco lento; Argos ejecuta su constructor, segmentación y reintentos reales con dobles de sus librerías; los recibos usan el empaquetador real con herramientas del sistema simuladas. Regla para nuevas contribuciones: prueba que demuestra el fallo primero, resultado verde después y no reemplazar el objeto bajo prueba.
- [ ] **Pruebas · Ejecutar la matriz del producto y guardar la evidencia real por paquete.** Separar las simulaciones de transporte y presentación de la inferencia real. Validar controles, activación y motor efectivo con el artefacto exacto por plataforma. El recibo de publicación debe vincular el resultado observado al SHA del paquete, no dar por ejecutada una prueba por el nombre de su trabajo de CI.

- [ ] **Aceleración por capacidad y paquete reproducible.** Mantener el cambio en esta misma rama. Un único ZIP por destino. Windows incluye siempre CUDA multiarquitectura: GitHub Actions y la máquina local ejecutan obs/build-windows-product.ps1, sin flags que cambien el payload. Verificar inferencia CUDA y respaldo CPU usando el mismo SHA-256; el runner sin GPU solo acredita CPU. En macOS Intel y Apple Silicon, calificar Metal con inferencia aislada y usar CPU si no se confirma. No cambiar binarios ni recursos después del empaquetado: ninguna instalación o publicación nueva se da por apta sin ejecutar el artefacto exacto y conservar su evidencia ligada a su SHA-256.

Los apartados siguientes son la bitácora anterior del repositorio y conservan su fecha de corte.

## Prioridad anterior (bitácora)

| ID | Siguiente paso | Evidencia y límite actual |
|---|---|---|
| F07 | **Antes de seguir afinando F06:** implementar y validar la opción GPU de Whisper, empezando por Windows/NVIDIA. | Pendiente. El runtime actual ejecuta Whisper en CPU. Después de Windows: Apple Silicon/Metal, y Mac Intel solo con backend y equipo de prueba compatibles. No bloquea las pruebas manuales ya preparadas. |
| W-01 | Verificar el panel final en el OBS habitual cuando no esté en uso. | ZIP privado `034451f` entregado: extracción con libOBS real, registro y retiro del dock con adaptador Qt sin escritorio, diseño azul, flotación, autoapertura única y cierre manual verificados. |
| W-02 | Probar en una escena y una red reales las dos fuentes de navegador y la radio. | El ZIP conjunto `034451f` se entregó y pasó libOBS/Qt, 10 tests Rust, JS/HTTP/SSE y reconstrucción offline de las fuentes incluidas. Falta la aceptación manual con OBS, un micrófono y un celular. |
| M-01 | Prueba física con micrófono, OBS y un celular. | El [PKG ARM64 integrado](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48902536037) pasó en frío/caliente y ya fue entregado en privado con sus fuentes y SHA-256. |
| I-01 | Probar en un equipo físico cuando esté disponible. | El [PKG Intel integrado](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48903428667) pasó en frío/caliente y se entregó en privado con fuentes y SHA-256. |

## Checklist de aceptación pendiente

- [x] **W-01, laboratorio:** validar el panel rediseñado, apertura automática, cierre manual, QR y retiro del dock; reunir fuentes y SHA-256 del mismo ZIP.
- [ ] **W-01, manual:** confirmar estilo a escala habitual, no robo de foco, «Siempre encima» y comportamiento desde el OBS de uso real.
- [x] **W-02, navegador aislado:** verificar píxeles transparentes, separación español/inglés, limpieza al cortar el servidor y reenganche con el mismo puerto en Chromium headless. HTTP/SSE del binario real también probado por loopback.
- [ ] **W-02, OBS manual:** probar los overlays en dos Fuentes de navegador dentro de un OBS aislado, con fondo realmente transparente en la composición. Verificar que no se crucen original/traducción y se borren si la radio se detiene.
- [ ] **W-02:** comprobar acceso por IP/QR desde un segundo dispositivo. En los modos sin clave solo se abre la lectura autorizada; diagnóstico y entrada PCM se mantienen privados. Confirmar que la URL persiste en dos sesiones con el mismo nombre/IP y puerto.
- [x] **M-01, CI ARM64:** verificar el panel y la cadena completa en el PKG integrado.
- [ ] **M-01, entrega y manual:** entregado con fuentes y SHA-256; falta verificar micrófono y teléfono en Mac físico cuando esté disponible.
- [x] **I-01, PKG aislado:** Whisper y WAV de Argos/Piper en frío y caliente, mismo QR, PCM intacto y cierre limpio.
- [x] **I-01, integración nativa x86_64:** repetir con panel y overlays en el PKG Intel integrado.
- [x] **I-02, CI:** verificar rueda CPU Intel, fuentes y SHA-256, y que el plugin y Qt incluyan solo la arquitectura requerida.
- [ ] **F07, Windows/NVIDIA primero:** confirmar receta y dependencias del binario CUDA; probar capacidad real y regreso a CPU, incluida la máquina con GPU física y rueda CPU.
- [ ] **F07, aceptación:** comparar p50/p95, RAM/VRAM y calidad contra CPU; probar cambio, carga concurrente de OBS y recuperación con el mismo QR/URL y audio original intacto. Repetir en Apple Silicon y, si es viable, Intel antes de anunciarlos.
- [ ] **F06:** medir con muestras independientes antes de cambiar los valores por defecto. El [benchmark sintético](pilot/SPEECH-HEURISTICS.md) confirmó 4/6 falsos positivos sin habla y detectó «Muchas gracias» en voz baja; «Gracias» aislado sigue pendiente.
- [ ] **Entrega:** repetir con celular real (Safari/Chrome), firewall/red LAN de la instalación y latencia/consumo durante un ensayo largo. Preparar PR integrado con una matriz explícita de plataformas y versión de OBS; pruebas físicas opcionales para v0.0.1 según indicación del responsable.

### Radio web: reenganche al volver a la pestaña

- [x] Jugador compartido en Windows y macOS: al volver a la pestaña, comprueba el flujo por señales de vida incluso si no hay voz. Si quedó congelado, abre una sola conexión con la misma URL y descarta audio antiguo; respeta las pausas voluntarias. Si el flujo sigue sano pero el navegador deja de avanzar en la reproducción, recupera el motor de audio sin reiniciar esa conexión.
- [ ] Confirmar en un teléfono físico (Safari/iPhone y Chrome): cambiar de pestaña, bloquear/desbloquear y volver a escuchar sin recargar. Si el navegador exige un gesto, verificar el botón «Reanudar audio».
- La prueba de navegador aislado se corre con `python3 -B pilot/check_radio_browser.py target/debug/pilot --browser chrome` y ChromeDriver disponible. Puede usarse `--binary` para aislar Chrome for Testing. El ensayo nativo valida el HTML y las señales de vida en los tres paquetes extraídos.

## Cerrado o demostrado en el alcance indicado

| Componente | Estado |
|---|---|
| Apple Silicon, paquete base | Prueba nativa fría/caliente sin red, Argos, recuperación con mismo QR y cierre. PKG privado entregado; panel nuevo y prueba física siguen pendientes. |
| Windows, arranque/radio/Argos | Prueba libOBS con audio sintético, cuelgue real simulado, audio original intacto, cierre y puertos libres. En OBS habitual el operador confirmó Argos después de preparar la caché. El ZIP corregido de descarga lenta fue entregado. |
| Windows, panel | El ZIP inicial se vio en OBS real; `034451f` verifica diseño de referencia y autoapertura en laboratorio. Falta probar esa revisión manualmente. |
| Filtro inicial F06 | 23 pruebas locales pasaron. El worker real no emitió con silencio ni acorde sintético y sí con voz baja, voz sobre acorde y voz después de una pausa. No es una validación general de música/canto. |
| Acceso y overlays F04/F05 | Probados en HTTP/SSE loopback con audio sintético: alcance por modo, separación del texto, limpieza, cambio/revocación de acceso y reproducción no regresionada. Chromium headless verificó el alfa y la reconexión. Quedan el compositor real de OBS y el segundo dispositivo; pasos en [Subtítulos](docs/captions.md). |

Al cerrar: anotar commit o ejecución, qué fue frío/caliente, cuál era el host real y qué se validó manualmente. No confundir «implementado», «pasó en laboratorio», «entregado» y «confirmado en uso».

## Evidencia CI previa a publicar

- [x] Ensayo nativo de producto completo en Windows x64, macOS Apple Silicon y macOS Intel: [run 48909432774](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48909432774). Ambos motores desde los paquetes extraídos en frío y con caché; cero archivos publicados. [Detalle](docs/native-release-conformance.md#hosted-evidence-green-on-all-three-architectures).
- [x] Validar en el laboratorio el dock del ZIP nativo de Windows y recuperar su radio con el mismo QR desde ese mismo ZIP.
- [x] Repetir las pruebas del dock y recuperación en el runner Windows; pasaron las tres plataformas en [run 48925795903](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48925795903).
- [ ] Conectar la evidencia y el par instalador/fuentes al tag de release en un entorno protegido. El responsable autorizó publicar v0.0.1 sin hacer obligatorias las pruebas manuales; el tag mantiene obligatoria la validación automática nativa.

## I/O no bloqueante – 16 de diciembre de 2026

- [x] Separar los eventos de subtítulos y limitar la cola de Piper. Usar avisos de PCM y configuración fuera del hilo de transcripción. [Diseño y pruebas](docs/nonblocking-io.md).
- [ ] Verificar el ZIP/PKG exacto en Windows x64, macOS Intel y Apple Silicon. Medir p50/p95 desde el fin de voz hasta el primer subtítulo visible y el primer sonido audible con distintos largos, carga y grabación activa. Conservar las pruebas de sentido, orden y ausencia de solapamiento.
