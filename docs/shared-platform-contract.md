# Contrato común de OBS LAN Interpreter

## Experiencia objetivo

Instalar un paquete, abrir OBS, añadir el filtro a una fuente y elegir idioma y modelo. Desde ahí, iniciar la radio, ver su estado y escanear el QR. El audio original de OBS nunca se modifica. El camino inicial común es Español → English con Whisper local, Argos opcional para traducir el texto y Piper para la voz. El soporte de otros idiomas se publica solo después de probarlo de punta a punta.

## Qué se comparte

- Captura al lado del audio original, segmentación y servidor de radio; mantener un solo protocolo y una web móvil.
- Una configuración versionable para idiomas, palabras clave, motor y modelo. Las opciones no disponibles no se ofrecen como si funcionaran.
- Un gestor de modelos con catálogo verificado, caché por usuario, barra de progreso y cambio sin descargar de nuevo un archivo ya validado. El motor anterior sigue disponible si falla el nuevo. Nunca tratar Turbo como traductor directo.
- Estado de servicio independiente de estado de modelo. Un estado listo no se infiere de que el proceso exista. Una instancia por sesión de OBS, cierre ordenado, sin matar procesos desconocidos. Puerto habitual 8765; si hay conflicto, informar y ofrecer una opción explícita.
- Una sola ruta de escucha por QR local, IP alternativa y subtítulos con tamaño ajustable.

## Qué puede variar

Ruta de instalación, empaquetado y firma, permisos de red/micrófono, apertura y propiedad del proceso por el sistema, y aceleración disponible. Windows no debería requerir WSL, Docker ni scripts al instalar; macOS no debería depender de abrir un Terminal. Las diferencias de capacidad se documentan en el README hasta que pasen la misma aceptación.

## Prueba de aceptación por plataforma

1. Instalar sobre un entorno limpio, habilitar el filtro en OBS y ver arranque/estado sin terminal.
2. Seleccionar un modelo ausente, observar progreso y esperar a listo. Reabrir con la red cortada y verificar que el modelo guardado funciona. Seleccionar otro y comprobar que un fallo no borra el anterior.
3. Probar micrófono real, pausa y tres frases en español; verificar texto y voz en inglés en un teléfono conectado a la red local, sin cambio en el audio original.
4. Abrir OBS dos veces, probar conflicto de puerto y cierre normal o inesperado. No dejar un servidor huérfano ni tocar otros procesos.
5. Habilitar el paquete de release solo si pasa esa ruta de extremo a extremo. Compilar o cargar el filtro no acredita traducción.

Primera parte implementada: contrato compartido de configuración y selección; se conservan los valores y catálogos disponibles en los pilotos existentes. Instalar el mismo runtime, portar la descarga dinámica a Windows y validar el pipeline en Intel siguen siendo trabajos separados de comprobación.
