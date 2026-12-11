# Subtítulos originales y traducidos en OBS

1. Activa el filtro **LAN Interpreter Capture** y espera que la radio esté lista.
2. En las propiedades del filtro, usa **Copiar URL del original** o **Copiar URL del traducido**. Si dice «esperando radio», vuelve a abrir el filtro.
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
