# Pruebas de I/O no bloqueante de Interpreter

- El filtro conserva el PCM original y escribe en su anillo acotado. Windows
  y macOS notifican al remitente cuando hay datos en lugar de sondear cada 8 ms.
  El remitente usa un socket no bloqueante y limita la espera de cada envío.
- El evento del original se emite al aceptar la transcripción; el traducido, al
  aceptar la traducción. Los overlays tienen cursores separados de la radio.
- Piper trabaja en orden en una cola acotada. Para varias oraciones en PCM,
  puede enviar la primera que Piper sintetice y después el resto. Las dos
  partes comparten el identificador de frase; no se vuelve a sintetizar el
  comienzo. El reproductor no mezcla frases.
- El lector de configuración y el grabador de texto trabajan fuera del hilo
  que reconoce/transcribe. Saturar Piper no frena la captura ni los overlays:
  se descarta el trabajo de voz nuevo si la cola está llena.
- El worker nativo, las pruebas y los recursos son compartidos por Windows
  x64, macOS Intel y macOS Apple Silicon. La receta Windows de producto es
  obs/build-windows-product.ps1, la misma que invoca el workflow de tags
  native-product-rehearsal.yml. El workflow Legacy capture build checks
  solo es una comprobación de compatibilidad y no publica artefactos.

## Medición

pilot/benchmark_worker_latency.py compara el worker anterior con el actual
usando Whisper, Argos y Piper reales, las mismas muestras y un runtime local.
Mide desde que se entrega un segmento WAV completo hasta cada evento de
subtítulo y primer paquete de audio. Informa p50/p95 y exige igualdad del texto
original y traducido en las muestras de prueba, con la grabación apagada y
encendida. No equivale a latencia desde el micrófono ni a audio efectivamente
reproducido. Usar --help para ver rutas de modelos y dependencias.

pilot/test_captions_transport.py abre los tres flujos HTTP/SSE del binario
real y retiene deliberadamente la voz hasta que el cliente recibe ambos textos.
pilot/test_speech_output.py prueba la cola, el orden, la saturación y la entrega
del primer bloque antes de sintetizar el resto. Los dobles representan
dependencias, no los componentes bajo prueba.

Falta medir del último sonido al primer cuadro del overlay y al primer audio
audible con el paquete final, en navegador y en OBS, y repetir con Metal en
cada Mac. No cambiar la heurística de segmentación ni el modelo para comparar.
