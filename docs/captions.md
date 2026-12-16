# Subtítulos originales y traducidos en OBS

1. Activa el filtro **LAN Interpreter Capture** y espera que la radio esté lista.
2. En las propiedades del filtro, usa **Copiar URL del original (.local)** o **Copiar URL del traducido (.local)**. Ambos tienen una opción **(IP)** si el nombre local no resuelve. Si falta la dirección, activa la radio y vuelve a abrir el filtro.
3. En OBS, agrega una **Fuente de navegador** por cada idioma que quieras mostrar. Desmarca «Archivo local», pega su URL y usa, por ejemplo, 1920 × 180. Mueve la fuente a la parte inferior de la escena. Si no quieres verla, desactiva esa fuente. Las páginas son transparentes y no reproducen audio.
4. Para escuchar, usa **Copiar URL de la radio**. Los subtítulos usan las frases que procesa el intérprete y se limpian al quedar sin texto o perder la conexión.

## Acceso local

- **Radio + overlays sin clave** es el valor de instalaciones nuevas y de filtros anteriores sin una elección explícita. Cualquiera que alcance el servicio en la misma LAN de confianza puede escuchar o leer.
- **Solo overlays sin clave** deja la radio protegida y permite leer los subtítulos sin clave.
- **Con clave** protege las tres páginas de escucha/visualización. No compartas una colección OBS exportada con URLs privadas: las Fuentes de navegador almacenan las URLs que pegaste.
- Ningún modo da acceso sin clave al modelo, a la sonda privada ni a la entrada PCM. No abras el puerto a Internet.
- La URL sin clave usa la misma IP y puerto. La IP debe mantenerse entre sesiones (por ejemplo, reserva DHCP), y el filtro/radio tienen que estar en ejecución. No es un enlace fuera de la LAN. En «Con clave», una nueva sesión puede requerir copiar otra vez las URLs.

## Verificación

`cargo test --locked`, `node pilot/test-caption-browser.cjs` y `node pilot/test-playback-queue.cjs`. Tras compilar `pilot`, ejecuta `python -B pilot/test_captions_transport.py <ruta-al-binario-pilot>`: usa audio sintetizado de prueba y un worker fijo, sin micrófono ni servidor existente.

### W-02: prueba física en OBS y un segundo dispositivo

1. Usa un OBS aislado o una escena de prueba fuera de la transmisión. Activa el filtro y espera **Radio activa**. En la escena, agrega una fuente **Color** y, encima, dos **Fuentes de navegador** con las URLs de **Original** y **Traducido**. Desmarca «Archivo local». Dales, por ejemplo, 1920 × 180 y ubícalas en franjas distintas para distinguirlas. El color debe verse por detrás y solo deben aparecer letras.
2. Desde otro dispositivo físico conectado por Wi‑Fi a la misma red de confianza (no la red de invitados ni datos móviles), abre ambas URLs o escanea el QR de la radio para verificar también el audio. Si el nombre local no resuelve, usa la URL por IP. No abras puertos ni cambies el firewall para esta prueba; si la red separa los clientes, anota el bloqueo y usa una red de prueba autorizada.
3. Di una frase inequívoca en español, por ejemplo «La puerta azul está abierta». Comprueba la misma frase solo en **Original**, su versión en inglés solo en **Traducido**, y el audio en inglés al escuchar la radio. Guarda solo el resultado de la prueba; no compartas enlaces con clave ni captures texto privado.
4. Deja de hablar y confirma que ambos textos desaparezcan. Cierra únicamente el OBS aislado y verifica que el teléfono y las fuentes se queden sin texto. Si vuelves a iniciar **sin clave**, con la misma IP y el mismo puerto, deja los enlaces abiertos y confirma que reciben una frase nueva sin repetir la anterior. En **Con clave** puede ser necesaria una URL nueva en otra sesión.
5. Para verificar el alcance con URL sin clave, copia el enlace en una ventana privada fuera de la sesión previa: **Solo overlays** debe mostrar los overlays pero no la radio sin clave, y **Con clave** debe rechazar las URLs privadas sin el parámetro. No es necesario probar ni tocar la entrada PCM.

La verificación automatizada de navegador usa Chromium headless y una fuente SSE sintética, no el compositor de OBS ni un segundo dispositivo. Ejecuta `node pilot/test-caption-chromium.cjs <ruta-a-Chrome-o-Chromium>` con Node 22 o posterior; usa un perfil temporal, solo loopback y no guarda capturas. La prueba HTTP/SSE existente usa el binario real de pilot y un worker sintético. Mantén los dos pasos físicos como pendientes hasta probarlos realmente.
