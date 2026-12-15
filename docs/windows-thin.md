# OBS LAN Interpreter para Windows x64 - borrador de prueba

Para OBS 33 con su formato actual de plugins. Usa **Extraer todo**, cierra OBS
y copia la carpeta `obs-lan-interpreter` incluida bajo `plugins` al directorio:

- OBS instalado: `%ProgramData%\obs-studio\plugins` (Windows puede pedir permiso).
- OBS portable: `plugins` dentro de la carpeta de ese OBS portable.

No se instala Python ni se descarga nada al copiar el plugin. No se modifica
el firewall, perfiles, escenas ni la instalación de OBS. En primer uso, la
preparación en segundo plano requiere internet y espacio para los componentes
locales; no necesita WSL ni Docker. El filtro debe mostrar estado/progreso.
Whisper, la voz Piper y Argos no se incluyen en el ZIP. Argos es opcional:
el runtime extra y los modelos se preparan solo al elegirlo. Los cachés
verificados pueden utilizarse sin conexión después de prepararlos.

El ZIP privado no es un instalador firmado y no corresponde a un release
publicado. Si Windows marca el archivo como descargado de Internet, verifica
primero su SHA-256 y origen. Si tu política de PowerShell lo bloquea, respétala;
no cambies la política global para instalarlo. Requiere el runtime VC++ que
usa OBS en Windows; el ZIP no lo redistribuye.

La descarga y el uso de Argos dependen de que la integración en el filtro
esté incluida y validada. Este borrador no prueba el flujo de OBS completo
ni autoriza publicar o distribuir un candidato. Resguarda el ZIP, sus fuentes
y los dos SHA-256 de la misma ejecución. El proyecto usa GPL-3.0-o-posterior;
consulta LICENSE y el aviso de Rust. OBS y los componentes descargados aparte
no forman parte del ZIP y conservan sus licencias.

## Aceleración de Whisper

El mismo ZIP de Windows x64 incluye un backend CUDA para varias generaciones
de NVIDIA y el arranque normal en CPU. Interpreter detecta la capacidad y las
bibliotecas CUDA 12 compatibles que ya estén instaladas. El panel indica el
motor efectivo. Si no puede cargar CUDA, utiliza CPU; el plugin no instala
controladores ni el Toolkit. No hay un ZIP distinto por GPU.

Para compilar, usa Windows x64, Visual Studio 2022 con C++ y CMake, Python 3.12,
Rust 1.100.1 y CUDA Toolkit 12.6 Update 1 (NVCC 12.6.68). El script
`obs/setup-windows-cuda-toolkit.ps1` prepara el Toolkit de compilación sin
instalar el controlador; no se ejecuta al instalar el plugin.
GitHub Actions y una compilación local usan el mismo comando del repositorio:

```powershell
./obs/build-windows-product.ps1 -Work C:/ruta/nueva/interpreter-build
```

En un equipo NVIDIA de pruebas, agrega `-ExpectedBackend cuda` para exigir
inferencia CUDA y probar además el modo CPU con ese mismo ZIP. La opción no
cambia el contenido del paquete. El runner estándar sin GPU valida solo CPU.

## Panel de radio
En OBS 33 para Windows abre **Paneles → OBS LAN Interpreter**. Arrastra la
barra del panel fuera de OBS para dejarlo flotando o vuelve a acoplarlo.
Muestra el estado de la radio y el modelo confirmado de Whisper. El QR y el enlace principal usan
el nombre `.local` del equipo, anunciado por el propio runtime mediante mDNS.
En la misma red, si el cliente bloquea multicast o no resuelve ese nombre,
copia el enlace de respaldo por IP del panel. Ambos usan el mismo puerto
y la misma clave en modo privado. No hace falta instalar Bonjour.
El panel no activa por sí solo el micrófono ni modifica la salida de OBS:
añade el filtro LAN Interpreter a la fuente que quieras traducir.

### Apertura del panel

En Windows, la primera vez que se activa un filtro en una sesión de OBS, el
panel de radio se abre flotante. Cerrarlo no detiene la radio ni vuelve a
abrirlo: se puede recuperar desde **Paneles → OBS LAN Interpreter**. Desde ese
menú o arrastrando el panel también se puede volver a acoplar. **Siempre encima**
se recuerda y solo afecta al panel flotante, no a la ventana principal.

El enlace y su QR respetan el modo de acceso local. Cuando la radio permite
escucha sin clave, el enlace se mantiene si no cambian la IP y el puerto. El modo
**Solo overlays** no quita la clave de la radio. Para agregar una **Fuente de
navegador** con subtítulos, usa las URLs original o traducida del filtro.