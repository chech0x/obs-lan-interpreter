# OBS LAN Interpreter

![OBS LAN Interpreter: interpretación de voz por la red local](docs/images/banner.png)

[![Pruebas nativas](https://github.com/chech0x/obs-lan-interpreter/actions/workflows/native-product-rehearsal.yml/badge.svg)](https://github.com/chech0x/obs-lan-interpreter/actions/workflows/native-product-rehearsal.yml)

## ¿Para qué sirve Interpreter?

El filtro copia una fuente de audio de OBS, transcribe y traduce al inglés en el equipo, y usa Piper para que el público escuche la traducción desde su celular. El audio original de OBS no cambia. Los subtítulos visuales se añaden como Fuentes de navegador.

### Del filtro a la radio local

![Flujo de Interpreter desde el filtro de OBS hasta la radio: cola de audio, Silero opcional, cierre de frase con Smart Turn opcional, Whisper, Argos y Piper](docs/images/flujo-interpreter.png)

El diagrama muestra la ruta con **Argos (ES → EN)**. El filtro entrega el audio original a OBS y envía una copia a una cola acotada; la captura no espera a que terminen los modelos. **Silero**, si lo activas, ayuda a detectar fragmentos con voz y a descartar los que contienen principalmente ruido o silencio antes de transcribir. No limpia ni modifica el audio original. **Smart Turn** hace otra tarea: estima si la persona terminó su idea, no si hay voz. La captura de OBS no espera al modelo.

Al activar Smart Turn, el panel flotante muestra **Preparando Smart Turn…** con una barra de progreso sin porcentaje. El modelo viene con el paquete compatible (unos 8,7 MB); la barra indica carga local, no descarga. Al terminar dice **Activo · CPU**. Si no puede cargarlo, queda el respaldo de 600 ms. Smart Turn usa CPU y no modifica la preferencia de GPU de Whisper.

## 1. Instala el plugin

Descarga el instalador de tu sistema desde [GitHub Releases](https://github.com/chech0x/obs-lan-interpreter/releases) y comprueba su SHA-256 con el archivo de la misma versión. Probado automáticamente con OBS Studio 33.1.0-beta1.

### Windows x64

ZIP terminado en `windows-x64.zip`.

Cierra OBS, extrae el ZIP x64 y copia la carpeta `obs-lan-interpreter` incluida bajo `plugins` a `%ProgramData%\obs-studio\plugins` (normal) o `plugins` dentro del OBS portable. Usa una versión compatible de OBS 33.

El mismo ZIP incorpora el backend de Whisper para CPU y la extensión CUDA para GPU NVIDIA compatibles. Para usar CUDA, el equipo debe tener un controlador NVIDIA compatible y las bibliotecas CUDA 12 `cudart64_12.dll`, `cublas64_12.dll` y `cublasLt64_12.dll` instaladas en una ubicación reconocida. Si no están disponibles o la GPU no es compatible, Interpreter usa CPU. El panel muestra el backend activo. Consulta los [requisitos de aceleración](docs/windows-thin.md#aceleración-de-whisper).

### Mac Apple Silicon

PKG terminado en `macos-arm64.pkg`.

Cierra OBS, abre el PKG de tu arquitectura e instala para el usuario actual. El filtro descarga y verifica las dependencias en el primer uso sin exigir que instales Python por separado. Los PKG no están notarizados; comprueba el SHA-256 y, si macOS presenta una advertencia, usa su [revisión individual](https://support.apple.com/102445) solo si confías en la procedencia. No desactives Gatekeeper.

### Mac Intel

PKG terminado en `macos-x86_64.pkg`.

Sigue los mismos [pasos de instalación de macOS](#mac-apple-silicon), pero usa el PKG Intel.

## 2. Configura Interpreter en OBS

### Primera vez: elige la entrada de la mesa

1. Si ya tienes la señal de la mesa en OBS, usa esa fuente. Si todavía no está configurada, ve a **Fuentes → + → Captura de entrada de audio** y elige la interfaz de audio o la conexión USB de la mesa. Comprueba que el medidor de esa fuente se mueva al hablar.
2. En el **Mezclador de audio**, abre el menú de esa fuente → **Filtros**. Pulsa **+** en filtros de audio y elige **LAN Interpreter Capture (lab)**. Agrega el filtro una sola vez. No es necesario duplicar ni reemplazar la pista original.
3. Para una transmisión en español, selecciona **Idioma de origen → Español**, **Idioma de destino → English**, **Modelo de Whisper → Base** (o **Small Q5** si está disponible) y **Motor de traducción → Whisper (desde audio)**. Habla una frase de prueba y espera a que aparezca **Radio activa**. La primera preparación de los componentes puede requerir internet.
4. Si la mesa entrega una mezcla completa, parte con esa señal. Si puedes enviar una mezcla auxiliar con las voces y menos música, pruébala: facilita el reconocimiento y no obliga a cambiar la mezcla al aire.

### Qué cambia cada ajuste

| Ajuste | Cuándo conviene usarlo |
| --- | --- |
| **Idioma de origen** | Es el idioma hablado, no el de los subtítulos. Fija **Español** si la mayor parte del evento será en español. **Automático** sirve si no sabes de antemano qué se hablará; en fragmentos cortos o con música puede detectar otro idioma. |
| **Idioma de destino** | En la configuración habitual, elige **English**: es el idioma del audio y del overlay traducidos. **Argos** en Interpreter admite **Español → English**. No asumas que otros destinos están disponibles solo porque puedes elegir otros idiomas de origen. |
| **Palabras clave** | Separa por comas nombres, siglas o vocabulario del evento, por ejemplo, en un evento chileno: `ENFA, Familia, Gracias Señor, bacán, cuestión, cosa, sipoh`. Son pistas para que Whisper reconozca lo que oye, no reemplazos obligatorios ni un glosario de traducción. Usa pocas y que sean relevantes para el audio. |
| **Modelo de Whisper** | **Base / Small Q5** son buenos puntos de partida para directo. Prueba **Medium Q5** si falla con nombres, acentos o frases complejas. **Large v3 Q5** puede mejorar el reconocimiento, pero no garantiza una mejor traducción y usa más memoria y tiempo de cálculo. Compara la misma frase y la demora antes del evento. El tamaño del archivo no es el total de RAM que usará. |
| **Silero (experimental)** | Si aparece en tu versión, pruébalo cuando música, ruido o silencio estén produciendo frases que nadie dijo. Es un detector de voz: ayuda a descartar fragmentos antes de traducir, pero no limpia la pista ni separa instrumentos. Puede confundir canto con habla o perder voces suaves. Haz una prueba con música, una pausa y alguien hablando bajo antes de dejarlo activo. |
| **Smart Turn (experimental, CPU)** | Desactivado por defecto. En los paquetes que lo incluyen, actívalo en **Mezclador → Filtros → LAN Interpreter Capture**. Usa una pausa breve y el tono de voz para estimar si terminó una idea. Si no lo confirma, conserva el corte por 600 ms de silencio. |

**Modelos Whisper.** En los paquetes nativos, el selector ofrece Tiny, Base, Small y Medium (también `.en`), Large v1/v2/v3 y Large v3 Turbo, además de Small Q5, Medium Q5 y Large v3 Q5. El tamaño mostrado es de descarga, no de RAM. Solo se baja el elegido si no está en caché. Los `.en` requieren origen Inglés. Turbo transcribe, pero no traduce audio a otro idioma: para español a inglés, prepara y selecciona **Argos**. Si prefieres traducir directamente con Whisper, elige otro modelo multilingüe. [Catálogo de whisper.cpp](https://github.com/ggml-org/whisper.cpp/blob/master/models/README.md).

### ¿Cuándo vale la pena preparar Argos?

- **Whisper (desde audio)** hace normalmente **dos pasadas por el mismo fragmento** cuando la voz no está en inglés: una para escribir el original y otra para traducir directamente el audio a inglés. Usa el mismo modelo, no dos modelos Whisper separados. Si el origen ya está en inglés, no necesita la segunda pasada.
- **Argos (texto ES → EN)** usa **una sola pasada de Whisper** para transcribir el español. Después Argos, un modelo de texto más pequeño, traduce esa transcripción al inglés y Piper lee el resultado. Al evitar la segunda pasada de audio puede responder más rápido, sobre todo con Whisper Medium o Large. No es garantía: mide con tu equipo; si Whisper se equivoca en el original, Argos recibe ese error.
- En **propiedades del filtro**, pulsa **Preparar Argos ES a EN**. En el panel flotante **OBS LAN Interpreter** puedes seguir la descarga y preparación cuando el indicador esté disponible. Puede tardar; conviene hacerlo antes del evento. Cuando termine, vuelve a abrir las propiedades si no se actualizaron y elige **Motor de traducción → Argos (texto ES → EN)**. Descargarlo no lo activa por sí solo. Pruébalo con unas frases del evento y comprueba que el panel muestre el motor activo. Una vez preparados los componentes y modelos, reutilízalos sin internet.

### Guardar original y traducción como texto

1. Con el filtro LAN Interpreter activo, abre **Paneles → OBS LAN Interpreter**. Debajo del QR están los dos botones de grabación; si la ventana está baja, desplázate hacia abajo.
2. Pulsa **Iniciar grabación** (verde). Cuando el panel diga **Grabando texto: original y traducido**, comienza a hablar. No hace falta iniciar la grabación de audio o video de OBS ni tener un oyente conectado.
3. Pulsa **Detener grabación** (rojo mientras está activa) y espera **Textos guardados en Documentos**. El color gris indica que ese botón no está disponible en el estado actual.

- Se guardan dos archivos de texto UTF-8, por ejemplo `obs-interpreter_20261214-122543-123_original.txt` y `obs-interpreter_20261214-122543-123_traducido.txt`. Comparten prefijo y fecha/hora local de inicio.
- Se escriben en la carpeta **Documentos** configurada por macOS o Windows (incluida una ubicación redirigida por el sistema). Cada frase final aceptada ocupa una línea en cada archivo.
- Interpreter no graba audio ni envía los textos. Solo registra las frases que el motor acepta después de iniciar y antes de detener la sesión. Si cierras OBS, se conservan los textos ya escritos y puedes iniciar otra grabación al volver.
- Si macOS pide acceso a **Documentos**, autoriza a OBS para que pueda guardar allí. En macOS, volver a OBS desde el Dock trae también la ventana principal, aunque el panel esté flotando.

## 3. Comparte la radio por QR o enlace local

Abre **Paneles → OBS LAN Interpreter** si no ves el panel flotante. Cuando la radio esté activa, escanea su QR desde un celular en la misma red local y pulsa **Escuchar**. Puedes compartir **Copiar enlace de escucha**.

- **Prefiere el nombre `.local`** que publica el panel mediante mDNS (Bonjour en macOS). Si la red lo resuelve, el nombre sigue siendo útil aunque cambie la IP del equipo. Usa **Copiar enlace por IP** solo como respaldo cuando el nombre no abra. Los dos equipos deben poder comunicarse por la LAN; una red de invitados puede aislarlos.
- **En Mac, si `.local` no abre:** ve al menú **Apple  → Configuración del Sistema → Privacidad y seguridad → Red local** y autoriza **OBS Studio** o el componente de Interpreter si macOS lo muestra como solicitante. Si el aviso aparece al iniciar la radio, permite el acceso de la app identificada. Luego vuelve a activar el filtro y prueba el QR; si hace falta, reabre OBS cuando no esté transmitiendo. En un segundo Mac que tampoco pueda abrir la radio, revisa el mismo permiso para el navegador si aparece allí. Si la IP funciona pero `.local` no, revisa además que ambos estén en la misma red y que esa red no bloquee mDNS. No desactives la seguridad del sistema ni abras puertos a internet. [Guía de Apple sobre el acceso a la red local](https://support.apple.com/es-cl/guide/mac-help/mchla4f49138/mac).
- **Sin clave para un directo interno:** en el filtro, **Acceso local (red LAN) → Radio + overlays sin clave** permite dejar instaladas las mismas URLs en las escenas y compartir la radio sin reemplazar una clave cada sesión. La dirección sigue dependiendo del nombre o IP y del puerto. Para los overlays, prefiere la URL **.local (mDNS)** para no depender de la IP; si usas el respaldo por IP, una reserva DHCP ayuda a conservarla. Cualquiera que alcance la radio en esa red puede escucharla o leerla: úsalo solo en una LAN de confianza.
- Para proteger la escucha y dejar visibles solo los subtítulos, elige **Solo overlays sin clave**. **Con clave** protege ambos y puede requerir volver a copiar las URLs en una sesión nueva. No compartas URLs privadas en una colección de escenas exportada.

## 4. Muestra subtítulos en este OBS o en otro

1. Con la radio activa, abre **propiedades del filtro** y pulsa **Copiar URL del traducido (.local)** para mostrar la traducción, o **Copiar URL del original (.local)** para mostrar lo reconocido en el idioma de origen. Cada opción tiene un botón equivalente **(IP)** por si el nombre local no resuelve. Si no aparece ninguna dirección, espera a que arranque la radio y vuelve a abrir las propiedades.
2. En el OBS que mostrará el texto, agrega una [**Fuente de navegador**](https://obsproject.com/kb/Browser-Source) a la escena, desmarca **Archivo local** y pega la URL. En otro OBS no necesitas instalar Interpreter para mostrar el overlay, pero sí poder acceder a la radio por la LAN.
3. Prueba con **1920 × 180** en una escena 1080p y ubícala abajo; ajusta el tamaño según tu diseño. Puedes añadir dos fuentes si quieres ambos idiomas. El fondo es transparente y estas URLs **no reproducen audio**. Para escuchar, usa el enlace de la radio.
4. El texto llega **casi en directo, por frases**: hay una demora para detectar el corte, transcribir y traducir. El audio suma la síntesis de voz. Prueba con una frase corta antes de salir al aire. Véase [más detalles de overlays y acceso](docs/captions.md).


### Cinco ejemplos de CSS para los overlays

En OBS, abre **Propiedades → CSS personalizado** de la **Fuente de navegador** y pega **un** ejemplo. Mantén la URL normal del overlay. Puedes usar un estilo para el original y otro para el traducido. Si una frase larga no cabe, ajusta `font-size` o aumenta la altura de la fuente. Para volver al estilo anterior, restaura el CSS que tenías.

<details>
<summary>1. Blanco nítido · tipografía sencilla y contorno oscuro</summary>

```css
body #caption {
  color: #fff;
  font-family: system-ui, sans-serif;
  font-size: clamp(22px, 4vw, 56px);
  -webkit-text-stroke: .04em #111;
  text-shadow: 0 2px 6px #111;
}
```

</details>

<details>
<summary>2. Tarjeta dorada · fondo oscuro y bordes redondeados</summary>

```css
body #caption {
  color: #ffe08a;
  font-family: Arial, sans-serif;
  font-size: clamp(22px, 4vw, 58px);
  background: rgba(17, 24, 39, .88);
  border: 1px solid #ffe08a;
  border-radius: 18px;
  width: fit-content;
  max-width: 90%;
  box-sizing: border-box;
  padding: .18em .55em;
  -webkit-text-stroke: 0;
  text-shadow: none;
}
body #caption:empty { display: none; }
```

</details>

<details>
<summary>3. Editorial · Georgia en cursiva para lecturas y citas</summary>

```css
body #caption {
  color: #fff4dc;
  font-family: Georgia, 'Times New Roman', serif;
  font-size: clamp(22px, 4.5vw, 60px);
  font-style: italic;
  font-weight: 600;
  text-shadow: 0 2px 5px #18121d;
}
```

</details>

<details>
<summary>4. Destello azul · resplandor fijo, sin parpadeo</summary>

```css
body #caption {
  color: #ecfeff;
  font-size: clamp(22px, 4vw, 56px);
  text-shadow: 0 2px 3px #062447, 0 0 .22em #38bdf8, 0 0 .42em #0284c7;
}
```

</details>

<details>
<summary>5. Alto contraste · letra grande para pantallas a distancia</summary>

```css
body #caption {
  color: #fff;
  font-family: Verdana, Arial, sans-serif;
  font-size: clamp(30px, 5.5vw, 76px);
  font-weight: 900;
  background: #111;
  width: fit-content;
  max-width: 92%;
  box-sizing: border-box;
  padding: .12em .4em;
  -webkit-text-stroke: 0;
  text-shadow: none;
}
body #caption:empty { display: none; }
```

</details>


## Desarrollo, pruebas y licencia

- [Especificación técnica](SPEC.md) y [tareas pendientes](TASKS.md).
- [Compilación y política de releases](docs/releases.md).
- [Paquete Windows](docs/windows-thin.md) y [paquete Apple Silicon](docs/apple-thin-handoff.md).
- Tests: `cargo fetch --locked` y `cargo test --locked --offline`. En Windows, prueba de captura con `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\obs\test-windows.ps1`.

El código propio se ofrece bajo [GPL v3 o posterior](LICENSE). Consulta [los requisitos para distribuir](docs/licensing.md).
