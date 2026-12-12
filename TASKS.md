# TASKS: Implementación y validación pendiente

Corte: 11 de diciembre de 2026, 21:07 Chile. Requisitos y criterios: [SPEC.md](SPEC.md).

## Prioridad actual

| ID | Siguiente paso | Evidencia y límite actual |
|---|---|---|
| W-01 | Verificar el panel final en el OBS habitual cuando no esté en uso. | ZIP privado `034451f` entregado: extracción con libOBS real, registro y retiro del dock con adaptador Qt sin escritorio, diseño azul, flotación, autoapertura única y cierre manual verificados. |
| W-02 | Probar en una escena y una red reales las dos fuentes de navegador y la radio. | El ZIP conjunto `034451f` se entregó y pasó libOBS/Qt, 10 tests Rust, JS/HTTP/SSE y reconstrucción offline de las fuentes incluidas. Falta la aceptación manual con OBS, un micrófono y un celular. |
| M-01 | Preparar entrega privada y probar en un Mac físico. | El [PKG integrado ARM64](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48902536037) validó el panel flotante, autoapertura única, overlays y Argos, en frío y caliente, con recuperación sin cambiar el QR. |
| I-01 | Integrar el motor Intel con panel y overlays. | El [PKG Intel aislado](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48901796430) pasó Whisper y Argos Float32 + Piper en frío y caliente, con el mismo QR y cierre limpio. |

## Checklist de aceptación pendiente

- [x] **W-01, laboratorio:** validar el panel rediseñado, apertura automática, cierre manual, QR y retiro del dock; reunir fuentes y SHA-256 del mismo ZIP.
- [ ] **W-01, manual:** confirmar estilo a escala habitual, no robo de foco, «Siempre encima» y comportamiento desde el OBS de uso real.
- [ ] **W-02:** probar los overlays en dos Fuentes de navegador dentro de un OBS aislado, con fondo realmente transparente en la composición. Verificar que no se crucen original/traducción y se borren si la radio se detiene.
- [ ] **W-02:** comprobar acceso por IP/QR desde un segundo dispositivo. En los modos sin clave solo se abre la lectura autorizada; diagnóstico y entrada PCM se mantienen privados. Confirmar que la URL persiste en dos sesiones con el mismo nombre/IP y puerto.
- [x] **M-01, CI ARM64:** verificar el panel y la cadena completa en el PKG integrado.
- [ ] **M-01, entrega y manual:** entregar con fuentes y SHA-256; verificar micrófono y teléfono en Mac físico cuando esté disponible.
- [x] **I-01, PKG aislado:** Whisper y WAV de Argos/Piper en frío y caliente, mismo QR, PCM intacto y cierre limpio.
- [ ] **I-01, integración:** repetir con panel y overlays en el PKG Intel integrado.
- [ ] **I-02:** verificar el PKG Intel exacto con la rueda CPU de Whisper sellada y sus fuentes/avisos; confirmar el modelo de voz permitido, dependencias y paquete x86_64; sumar el dock macOS cuando el motor quede estable.
- [ ] **F06:** calibrar con voz débil, conversación sobre música, instrumental, canto y ruido de sala; medir alucinaciones y pérdida de habla. No marcar un acorde sintético como prueba de música general. Evaluar clasificador adicional solo si agrega valor sin recortar voz real.
- [ ] **Entrega:** repetir con celular real (Safari/Chrome), firewall/red LAN de la instalación y latencia/consumo durante un ensayo largo. Preparar PR integrado con una matriz explícita de plataformas y versión de OBS; no publicar hasta aprobarla.

## Cerrado o demostrado en el alcance indicado

| Componente | Estado |
|---|---|
| Apple Silicon, paquete base | Prueba nativa fría/caliente sin red, Argos, recuperación con mismo QR y cierre. PKG privado entregado; panel nuevo y prueba física siguen pendientes. |
| Windows, arranque/radio/Argos | Prueba libOBS con audio sintético, cuelgue real simulado, audio original intacto, cierre y puertos libres. En OBS habitual el operador confirmó Argos después de preparar la caché. El ZIP corregido de descarga lenta fue entregado. |
| Windows, panel | El ZIP inicial se vio en OBS real; `034451f` verifica diseño de referencia y autoapertura en laboratorio. Falta probar esa revisión manualmente. |
| Filtro inicial F06 | 23 pruebas locales pasaron. El worker real no emitió con silencio ni acorde sintético y sí con voz baja, voz sobre acorde y voz después de una pausa. No es una validación general de música/canto. |
| Acceso y overlays F04/F05 | Probados en HTTP/SSE loopback con audio sintético: alcance por modo, separación del texto, limpieza, cambio/revocación de acceso y reproducción no regresionada. Queda validación visual y LAN física W-02. |

Al cerrar: anotar commit o ejecución, qué fue frío/caliente, cuál era el host real y qué se validó manualmente. No confundir «implementado», «pasó en laboratorio», «entregado» y «confirmado en uso».
