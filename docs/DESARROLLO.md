# Desarrollo

## Arquitectura

`recortador/core` no depende de Qt y puede usarse y probarse sin ventana. `recortador/ui` depende de `core`, nunca al revés.

| Módulo | Responsabilidad |
|---|---|
| `core/timecode.py` | Convierte texto en segundos y da formato a tiempos y tamaños |
| `core/planner.py` | Funciones puras que validan los valores y devuelven `Segment` |
| `core/media.py` | Localiza FFmpeg y lee los datos del video (`probe`, `MediaInfo`) |
| `core/cutter.py` | `Exporter`: ejecuta FFmpeg, informa del progreso, cancela y entrega los archivos |
| `ui/window.py` | Ventana principal, formularios, validación y atajos |
| `ui/timeline.py` | Línea de tiempo: posición, tiradores y marcas de corte |
| `ui/worker.py` | `ExportWorker`: exporta en otro hilo y comunica el resultado con señales |
| `ui/theme.py` | Colores y hoja de estilos |

`TimeError`, `PlanError` y `VideoError` llevan mensajes aptos para el usuario. `VideoError.detail` guarda la salida técnica.

## Flujo de una exportación

1. Al cambiar un campo, `MainWindow.refresh()` llama a `_plan()`, que interpreta el texto y calcula `self.segments` o, por tamaño, `self.max_bytes`. Si hay un error, desactiva el botón.
2. `MainWindow.export()` crea un `ExportWorker` con la operación: `cut`, `split` o `split_by_size`.
3. `Exporter` comprueba el espacio libre y crea una carpeta temporal en el destino.
4. `cut` y `split` ejecutan FFmpeg una vez por tramo. `split_by_size` analiza los paquetes, planifica y divide en una sola pasada. El progreso se lee de `-progress pipe:1`.
5. Cada archivo se comprueba con `probe()`.
6. `_deliver()` elige nombres libres y mueve los archivos al destino.
7. El worker emite `succeeded`, `failed` o `cancelled`, y la ventana se actualiza.

Cancelar mata el proceso de FFmpeg; la carpeta temporal se borra al salir del bloque `with`.

## Decisiones

- **Carpeta temporal y renombrado.** FFmpeg escribe en `.recortador-*`, dentro del destino. Un fallo o una cancelación durante la exportación no deja archivos a medias, y al estar en el mismo disco mover el resultado es inmediato. Los nombres se eligen al final para no sobrescribir.
- **Recodificación obligatoria en algunos formatos.** Al copiar, FFmpeg arranca en el fotograma clave anterior al inicio. MP4, MOV y M4V ocultan el sobrante con su lista de edición; los demás lo mostrarían. `requires_exact()` detecta esos casos y `exact_suffix()` decide la extensión.
- **Muxer `segment` para el tamaño.** Divide en una sola pasada y sin recodificar, sin repetir ni perder fotogramas entre partes. Los cortes se piden por número de fotograma (`-segment_frames`), no por tiempo: así no importa que audio y video empiecen en instantes distintos.
- **ffprobe por paquetes.** El bitrate medio no sirve para garantizar un máximo. `_read_packets()` obtiene el tamaño real de cada paquete y `plan_by_size()` agrupa los bloques entre fotogramas clave, sumando un coste estimado del contenedor (`PACKET_OVERHEAD`, `FILE_OVERHEAD`, `SIZE_MARGIN`).
- **Verificación posterior del tamaño.** Ese coste es una estimación, así que se mide cada parte generada. Si alguna supera el máximo, se repite con un límite menor, hasta 4 intentos en total; después se devuelve un error y no se entrega nada.
- **Entorno en una ruta corta.** Qt no carga el reproductor si la ruta se acerca al límite de 260 caracteres de Windows. Por eso `Recortador.bat` usa `%LOCALAPPDATA%\Recortador\venv` y no una carpeta del proyecto.
- **stderr a un archivo temporal.** Una tubería sin leer podría llenarse y bloquear FFmpeg.

## Pruebas

```
python -m pip install -r requirements-dev.txt
python -m pytest
```

Necesitan FFmpeg con `libx264`, `libvpx` y `libopus`. Generan sus propios videos de 12 segundos. Las de interfaz usan la plataforma `offscreen` de Qt, sin abrir ventanas. Si la vista previa falla en tu entorno, créalo en una ruta corta.

## Añadir un modo

1. **Plan:** añade en `core/planner.py` una función que valide los valores y devuelva `Segment` o una lista; lanza `PlanError` con un mensaje claro.
2. **Exportación:** si el resultado son tramos, `cut` y `split` ya bastan. Si no, añade un método público a `Exporter` que use `_workspace()`, `_run_ffmpeg()`, `_require_output()` y `_deliver()`.
3. **Interfaz,** en `ui/window.py`:
   - añade la constante junto a `FROM_START, RANGE, SPLIT` y el texto del botón en `_build_panel()`;
   - crea el formulario con `_form()` y `_field()` y añádelo a `self.forms` en el mismo orden;
   - amplía `_active_fields()` y `_plan()`, y da un valor inicial en `_fill_defaults()`;
   - revisa `export()`, que elige la operación según `max_bytes` y el modo.
4. **Pruebas:** cubre el plan en `tests/test_planner.py`, la exportación en `tests/test_cutter.py` y el flujo en `tests/test_ui.py`.

Para una variante de Dividir, los pasos son los mismos, pero con `EQUAL, CUSTOM, SIZE`, `_build_split()` y `_plan_split()`.
