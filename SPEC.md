# SPEC: Intérprete LAN para OBS

Estado: borrador verificable, anterior a la implementación.
Entorno de prueba inicial: Windows x64, OBS Studio 33.1.0-beta1. No se instala el plugin en el OBS en uso durante el desarrollo.

## Resultado
Un filtro de audio seleccionable en OBS captura la fuente donde se coloca (por ejemplo, Mic/Aux o una entrada dedicada), sin modificar su señal. El intérprete segmenta habla, transcribe, traduce y sintetiza en vivo. Un servidor compañero reproduce solo la voz traducida en celulares de la misma LAN. V1: español a inglés; origen seleccionable entre los admitidos por el modelo, destino seleccionable solo si hay un traductor y una voz local para ese idioma. El sistema no transmite por OBS, no añade pistas ni inserta subtítulos. No requiere archivos intermedios. Guardar texto para diagnóstico será optativo, desactivado de fábrica.

## Arquitectura
1. Filtro libobs mediante un adaptador C mínimo, compilado con la plantilla oficial; núcleo y servicio compañero en Rust. La unión usa ABI C y evita que las excepciones atraviesen la frontera. El callback entrega el audio original intacto y copia a una cola acotada preasignada; nunca espera red, disco o inferencia. Un consumidor fuera del callback prepara PCM mono 16 kHz.
2. Servicio compañero: por defecto descarga una vez un modelo multilingüe whisper.cpp versionado, verifica su integridad y lo cachea. Opción de seleccionar archivo ya instalado; servidor Whisper local existente como adaptador posterior, con prueba de compatibilidad y timeout, no dependencia del Docker actual. Sin nube durante la sesión. Usar modelos multilingües compatibles con traducción, no modelos .en ni turbo en la ruta de traducción Whisper.
3. Cierre de frases: VAD + pausa de 600 ms como hipótesis inicial; silencio no produce frases. Si el habla sigue, cerrar preferentemente en una frontera disponible y aplicar un tope de 7 s. No descartar voz en la frontera, publicar solo segmentos finales con secuencia monotónica. Sin exigir puntuación completa para impedir latencia sin límite. Ajustar umbrales con audio en español de la MR18.
4. Separar transcripción, traducción y TTS como contratos. Para la primera prueba medir Whisper directo a inglés desde el mismo tramo contra transcripción en español + traductor textual local. Si se requieren ambas salidas y se elige la ruta directa, son dos inferencias y hay que medir su costo. Para destinos diferentes del inglés usar un traductor textual local compatible. En V1, Piper es el motor TTS local y usa una voz inglesa. OBS conserva la voz original en español; la radio lleva solo el audio en inglés generado por Piper. Revisar la licencia del motor y de la voz elegida antes de empaquetar.
5. Radio: WebRTC de solo recepción con Opus como objetivo, una síntesis compartida entre oyentes, sin transmitir el original. Página del reproductor y señalización en el servicio compañero. Descubrimiento por mDNS/DNS-SD en red local; publicar también URL con IP y QR. Evaluar la ruta de señalización y HTTPS en Safari/Chrome reales; no suponer confianza en un certificado local ni que mDNS cruza VLAN o redes de invitados. Sin abrir puertos hacia Internet. Botón explícito de reproducir, código de sala para conexiones y control de inicio/parada. La interfaz LAN se elige explícitamente; el canal de ingreso desde OBS queda en loopback.
6. Cola acotada también para voz. Si inferencia o TTS no siguen el ritmo, omitir tramos atrasados según política explícita y mostrar cuántos; no narrar varios minutos de retraso ni cambiar el audio original. Si reinicia el servicio, el filtro deja pasar la fuente sin esperar. No conservar audio ni transcripciones por defecto.

## TDD (Chicago, rojo → verde → refactor)
- Segmentador puro: fixture PCM con silencio, voz, pausas breves y finales, voz continua, audio fragmentado y límite exacto. Para cada caso verificar emisión única, timestamps, orden y tope; usar el segmentador real. Probar cambios de tamaño de chunk sobre la misma señal.
- Captura: probar que el callback pasa el audio intacto y entrega copia al consumidor; simular cola llena con la implementación real, sin bloquear. Prueba de carga, desconexión y apagado con cola real.
- Motores: integración con un WAV propio o sintético en español. Reconocer frases y palabras clave (no igualdad exacta del modelo); comprobar inglés inteligible y audio decodificable, registrar latencia por etapa. Fallos de modelo ausente, checksum erróneo e idioma sin motor no activan la radio silenciosamente.
- Radio: dos clientes reales (Safari iOS y Chrome Android), mismo audio ordenado, reconexión, acceso por IP cuando falla mDNS y aislamiento de clientes lentos. Verificar en red del evento, donde el Wi-Fi puede aislar dispositivos.
- Paquetes: Windows x64 y macOS (arm64; universal si se valida también Intel). CI en sistemas nativos, smoke test de carga y desinstalación; firma/notarización para distribución macOS. Probar tanto la versión instalada de OBS como una estable soportada, sin asumir compatibilidad binaria.
- Fixtures, reloj controlado y adaptadores de prueba solo en las fronteras: no mockear el objeto bajo prueba.

## Primer uso desde OBS (requisito pendiente)

- Un instalador por plataforma incluye el filtro y el proceso de radio en Rust, con sus componentes ejecutables. No requiere instalar la radio, Python ni un servicio de sistema aparte; no se registra al inicio de sesión. Los modelos se preparan en una caché de usuario verificada. Si faltan, el primer uso muestra la descarga, su avance real y opciones para cancelar o reintentar. Con los modelos ya disponibles, puede arrancar sin Internet.
- Al agregar y habilitar el filtro por primera vez, el puente de OBS solicita el arranque en segundo plano fuera del callback de audio y del hilo de interfaz. Si ya existe un servicio compatible, se reutiliza. La radio no anuncia todavía en la LAN hasta estar lista y tener la interfaz configurada. Los avisos de red del sistema operativo no se eluden; si se deniegan o hay varias interfaces LAN posibles, mostrar el paso concreto sin alterar el audio original.
- En las propiedades del filtro: estado **Preparando intérprete**, **Descargando modelos** cuando corresponda, **Iniciando radio** y **Radio lista** solo después de verificar que motores y servidor respondan. Al quedar lista, mostrar URL .local y dirección IP o QR. En error, mostrar la causa y **Reintentar** sin abrir una segunda instancia. Nunca mostrar progreso estimado como si estuviera medido.
- Pruebas de aceptación: instalación limpia sin servidor previo; descarga fallida y reintento; segundo arranque reutiliza la instancia; no se transmite antes de que el servidor esté listo; permiso de red rechazado; cierre de OBS durante la preparación; segunda apertura con modelos en caché y sin Internet. El audio original de OBS debe pasar intacto en todos los estados.

## Ciclo de vida de la radio (requisito de aceptación)

- Una sola instancia por equipo, incluso al abrir dos copias al mismo tiempo o lanzar desde OBS y desde el ejecutable. Adquirir un bloqueo exclusivo del sistema operativo, con nombre o ubicación estable e independiente del usuario, puerto y carpeta de instalación, antes de abrir puertos, cargar modelos o anunciar mDNS. Mantenerlo hasta terminar el cierre. Si no se puede adquirir o comprobar el bloqueo, no iniciar una segunda radio. Informar «La radio ya está en ejecución» al detectar otra instancia y terminar sin tocarla; diferenciar un error de permisos. No usar la mera existencia de un archivo ni matar procesos ajenos.
- Apagado ordenado por el control Detener, cierre de la aplicación o señal de terminación soportada. La transición es idempotente: cortar entrada y nuevas conexiones, retirar el anuncio mDNS, descartar la cola pendiente y permitir terminar solo el fragmento que ya se está emitiendo. Plazo total propuesto: 5 s; al vencer, cancelar el trabajo restante. Cerrar sesiones y puertos, detener los procesos auxiliares propios y liberar el bloqueo al final. El original de OBS sigue intacto.
- Para el modo gestionado por OBS, cerrar la radio cuando se cierre la ultima sesion de control de OBS. En una salida normal, OBS notifica el cierre; ante una caida, el servicio detecta el cierre del IPC local o un timeout de salud si este queda atascado y aplica el mismo apagado. El silencio en el audio no cuenta como perdida de sesion. Validar la salida normal y el cierre forzado de OBS con un proceso auxiliar de prueba.
- TDD con procesos reales: dos arranques simultáneos producen exactamente una radio; la segunda no anuncia ni se conecta y deja a la primera intacta. Verificar cierre con y sin oyentes, con trabajo activo y con un motor bloqueado, y reinicio inmediato sin puertos ni procesos huérfanos. Simular caída forzada y comprobar que no queda un bloqueo persistente tras salir. Validar en Windows y macOS.

## Hitos y aceptación
A. Iteración 1: rojo/verde del segmentador offline y filtro que copia PCM sin alterar OBS.
B. Corte vertical: un WAV en español entra al filtro y dos teléfonos escuchan inglés por LAN. Una segunda ejecución sin Internet debe funcionar con modelos ya cacheados.
C. Medir desde fin de frase real hasta primer sample reproducido (p50/p95), además de retardo de cola, pérdidas y consumo con OBS grabando. Meta inicial a validar: p50 menor a 3 s y p95 menor a 5 s, sin acumulación en ensayo de 30 minutos. Medir en Windows y luego en Mac antes de comprometer estas cifras.
D. Empaquetado reproducible y piloto en red real. No publicar ni cambiar configuración de producción en esta etapa.

## Referencias
- https://docs.obsproject.com/reference-sources
- https://github.com/obsproject/obs-plugintemplate
- https://github.com/ggml-org/whisper.cpp/blob/master/examples/cli/README.md
- https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy

