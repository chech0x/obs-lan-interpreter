# SPEC: OBS LAN Interpreter

Alcance de la versión de prueba. El estado por plataforma, las pruebas y los pendientes viven en [TASKS.md](TASKS.md). Que una función pase en laboratorio no significa que esté en `main`, en un paquete publicado o validada en un evento real.

## F01. Audio e interpretación en vivo

- Filtro para una fuente de audio de OBS. Pasa el original sin cambios y copia el PCM a una cola acotada. El callback no espera inferencia, disco ni red.
- Flujo local: segmentación y admisión de habla → Whisper → traducción Whisper o Argos → Piper. La ruta inicial es español a inglés; Argos solo aparece para pares de idiomas admitidos y una vez preparado. No etiquetar como Argos una salida de respaldo.
- OBS conserva su mezcla. Los celulares reciben solo la voz traducida por la radio local. Los subtítulos se agregan a una escena únicamente si el operador añade una Fuente de navegador. No guardar grabaciones ni transcripciones por defecto.

## F02. Instalación y ciclo de vida

- Un paquete por plataforma y arquitectura: Windows x64, Mac Apple Silicon y Mac Intel x86_64. El filtro arranca el servicio sin consola, WSL ni Docker. La primera preparación obtiene dependencias y modelos verificados por SHA-256; una vez preparados, reutiliza la caché sin internet.
- Mostrar el modelo activo, descarga, validación y carga. Argos es opcional y se prepara en segundo plano, sin detener Whisper ni la radio. Una descarga que sigue avanzando no se corta por un plazo fijo de cuatro minutos; el supervisor controla inactividad y un tope total, muestra avance y permite reintentar.
- Una radio por ámbito del bloqueo vigente. La segunda instancia no pisa puertos, no muestra el QR ajeno ni mata procesos que no posee. Al colgarse el servicio, recuperar la radio en el mismo origen, puerto y enlace de la sesión. Al cerrar OBS, retirar el anuncio local, cerrar listeners y terminar solo los procesos propios.
- El contrato probado de la radio usa HTTP local y eventos SSE con clips PCM WAV limitados. WebRTC/Opus queda como alternativa futura, no como requisito del paquete actual. Si la radio no sigue el ritmo, mantener colas acotadas y no acumular minutos de retraso.

## F03. Panel flotante

- Panel desmontable de OBS accesible también en **Paneles → OBS LAN Interpreter**. Se abre flotando una vez por sesión al activar un filtro, cuando OBS está listo, sin robar foco. Si se cierra manualmente, no se vuelve a abrir por actualizaciones del motor, reconexión ni filtrado de audio; el operador puede volver a abrirlo o acoplarlo.
- Recuperar el panel compacto y vertical: fondo azul oscuro, título **Panel de radio local**, estado destacado de la radio, modelo, QR grande centrado, enlace, botón ancho **Copiar enlace de escucha** y opción **Siempre encima**. Mantener contraste, navegación y escalado. El QR y el enlace corresponden al modo de acceso activo y se deshabilitan si el servicio no está listo.
- Windows tiene prioridad. Reutilizar el mismo panel en macOS, con el SDK Qt del host, sin distribuir un segundo Qt. Abrir o cerrar el panel no cambia las escenas ni la mezcla de audio.

## F04. Dos overlays de texto

- Mostrar dos enlaces copiables en las **propiedades del filtro**, uno para **Texto original** y otro para **Texto traducido**. Cada enlace agrega una Fuente de navegador de OBS independiente con fondo transparente, sin audio ni recursos remotos.
- Cada página y su flujo reciben solo su texto. Renderizar como texto, no como HTML. Al expirar el último segmento, perder conexión o revocar acceso, limpiar la pantalla; el cliente puede reconectar sin conservar el texto viejo.
- Validar las dos fuentes juntas en una escena y en el video compuesto. No asumir que pasar un test web o de libOBS equivale a probar el navegador integrado de OBS.

## F05. Acceso LAN y URL estable

- **Radio y overlays sin clave** por defecto en la red local, según la última decisión del operador. También se puede elegir **Solo overlays sin clave** o **Con clave**. Mantener elecciones explícitas existentes. Si todavía no hay configuración válida o no se puede leer, no abrir acceso sin clave.
- El acceso sin clave solo cubre lectura para oyentes y overlays; nunca abre controles, diagnóstico privado ni entrada PCM. No ampliar la interfaz de escucha ni abrir puertos hacia internet. Advertir: quien esté en la misma LAN puede escuchar/ver cuando se habilita el alcance correspondiente.
- Sin clave, los enlaces persisten entre sesiones mientras se mantenga el nombre local o la IP y el puerto. Probar `.local` y usar IP como respaldo en redes que no resuelven mDNS. El acceso activo, la URL copiada y el QR deben coincidir.

## F06. Filtro de habla y alucinaciones

- Aplicar una defensa por capas antes de Piper: energía por ventanas, VAD y pausas, luego admisión según confianza disponible, evidencia acústica y repetición. Las frases típicas de alucinación son una señal contextual: **«gracias» real se conserva**. No inventar métricas que el backend no entregue ni aplicar una lista negra absoluta.
- Pruebas locales primero (rojo → verde → refactor): silencio, ruido/tono de prueba, voz clara y débil, voz mezclada, pausa larga, créditos y bucles de texto. Mantener el PCM original y no sintetizar una frase que no pasó el filtro.
- Los acordes sintéticos no validan rechazo de música instrumental o canto en general. Para reclamarlo, usar un corpus etiquetado y medir falsos positivos, pérdida de habla y latencia. Silero y clasificadores opcionales requieren revisar integración, rendimiento, licencia y huellas de los modelos; no habilitarlos por su nombre ni por una sola prueba.

## Criterio para cerrar una entrega

1. Tests unitarios locales con el componente bajo prueba real; adaptadores solo en las fronteras. Captura intacta, colas y apagado probados.
2. Paquete exacto extraído y probado en su arquitectura: arranque, caché en frío y reutilización sin red, audio de Whisper y de Argos identificado, QR estable al recuperar y cierre limpio.
3. Indicar por separado pruebas en OBS real: micrófono, capas de subtítulos, panel y reproducción con celular en la red local. Medir p50/p95 desde fin de frase a audio antes de prometer cifras.
4. Código fuente correspondiente y huellas del paquete que se entrega. Un PKG de prueba sin notarizar no es un release público. La matriz pública debe pasar completa antes de publicar.

Referencias del proyecto: [OBS](https://docs.obsproject.com/reference-sources), [plantilla oficial de plugins](https://github.com/obsproject/obs-plugintemplate), [whisper.cpp](https://github.com/ggml-org/whisper.cpp).
