# Recortador

![Python 3.10 o posterior](https://img.shields.io/badge/Python-3.10_o_posterior-3776AB.svg)
![PySide6 6.8 o posterior](https://img.shields.io/badge/PySide6-6.8_o_posterior-41CD52.svg)
![FFmpeg](https://img.shields.io/badge/FFmpeg-requerido-007808.svg)
![Plataforma: Windows](https://img.shields.io/badge/Plataforma-Windows-0078D4.svg)
![Pruebas: pytest](https://img.shields.io/badge/Pruebas-pytest-0A9EDC.svg)

Aplicación de escritorio para Windows que recorta videos y los divide en partes con FFmpeg. El video original nunca se modifica.

## Requisitos

- Windows.
- Python 3.10 o posterior.
- FFmpeg: hacen falta `ffmpeg.exe` y `ffprobe.exe`. La aplicación los busca en este orden:
  1. La carpeta indicada en la variable de entorno `RECORTADOR_FFMPEG`.
  2. La carpeta `ffmpeg/` del proyecto, con los dos ejecutables directamente dentro.
  3. El `PATH`.

## Abrir la aplicación

Haz doble clic en `Recortador.bat`. La primera vez crea un entorno de Python en `%LOCALAPPDATA%\Recortador\venv` e instala PySide6; necesita conexión a internet y tarda unos minutos.

También puedes abrirla a mano desde la carpeta del proyecto. La ruta del video es opcional:

```
python -m pip install -r requirements.txt
python -m recortador "C:\Videos\clase.mp4"
```

## Uso

1. Arrastra un video a la ventana o pulsa **Elegir video**.
2. Elige un modo y rellena sus campos. Debajo aparece un resumen o el motivo por el que el valor no es válido.
3. Comprueba la carpeta en **Guardar en**. Por defecto es la del video original.
4. Pulsa el botón principal. Puedes cancelar mientras exporta; en ese caso no se guarda nada.

En la línea de tiempo, haz clic para moverte por el video y arrastra los tiradores para ajustar el recorte.

### Desde el inicio

Guarda desde el segundo cero hasta la duración indicada. Ejemplo: `1:30` guarda el primer minuto y medio.

### Rango

Guarda lo que hay entre **Inicio** y **Final**. Ejemplo: de `2:00` a `5:30` se obtiene un video de 3 minutos y medio. **Usar la posición actual** copia el punto en el que está la reproducción.

### Dividir

| Opción | Ejemplo | Resultado en un video de 1 hora |
|---|---|---|
| Partes de igual duración | `25:00` | 3 partes: 25, 25 y 10 minutos |
| Partes de distinta duración | `10:00, 5:30, 20:00` | Esas 3 partes y una cuarta con los 24:30 restantes |
| Tamaño máximo por parte | `500` | Partes que no superan 500 MB |

Cada parte debe durar al menos 1 segundo y el máximo es de 500 partes.

Sobre el tamaño máximo:

- 1 MB son 1.000.000 bytes. El Explorador de Windows usa 1.048.576, así que muestra una cifra algo menor.
- El mínimo es 1 MB y el valor debe ser menor que el tamaño del video.
- Nunca recodifica. Solo puede cortar en fotogramas clave, por lo que las partes tienen duraciones distintas y suelen quedar por debajo del límite.
- El número de partes que se muestra antes de empezar es una estimación.

## Formatos de tiempo

| Escribes | Significa |
|---|---|
| `90` | 90 segundos (no 90 minutos) |
| `1:30` | 1 minuto y 30 segundos |
| `90:00` | 90 minutos |
| `1:02:03` | 1 hora, 2 minutos y 3 segundos |
| `0:12.5` o `0:12,5` | 12 segundos y medio |

En la lista de duraciones, separa los tiempos con comas, espacios o punto y coma. Ahí la coma siempre separa, así que los decimales van con punto: `10.5`.

## Corte rápido y corte exacto

- **Rápido** (por defecto): copia el video y el audio sin recodificar. Es casi inmediato y no pierde calidad, pero el final puede variar unas décimas.
- **Exacto** (casilla **Corte exacto**): recodifica a H.264 y AAC. Tarda más y ajusta mejor los límites.

En formatos distintos de MP4, MOV y M4V, los recortes que no empiezan en cero y las divisiones por duración se recodifican siempre; la aplicación lo avisa. Al recodificar se mantiene el formato en MP4, MOV, M4V y MKV; los demás se guardan como MP4, sin subtítulos.

## Archivos de salida

Con un original llamado `clase.mp4`:

- Recorte: `clase_recorte.mp4`
- División: `clase_parte_01.mp4`, `clase_parte_02.mp4`...

Nunca se sobrescribe un archivo. Si el nombre ya existe se añade un número, como `clase_recorte (2).mp4`. En una división, todas las partes llevan el mismo número.

## Atajos de teclado

| Tecla | Acción |
|---|---|
| Ctrl+O | Elegir video |
| Espacio | Reproducir o pausar; si un botón o casilla tiene el foco, lo activa |
| Flecha izquierda / derecha | Retroceder / avanzar 5 segundos |
| I / O | Marcar inicio / final en la posición actual (modo Rango) |
| Intro, en un campo | Empezar la exportación |

Mientras escribes en un campo, las teclas actúan sobre el texto.

## Solución de problemas

- **"No se encontró FFmpeg"**: revisa las ubicaciones de Requisitos y vuelve a abrir la aplicación.
- **"No se pudo preparar la aplicacion"**: comprueba la versión de Python y la conexión, y ejecuta de nuevo `Recortador.bat`. Si persiste, borra `%LOCALAPPDATA%\Recortador\venv` antes.
- **"La vista previa no está disponible"**: el reproductor no admite ese video, pero puedes recortarlo igualmente.
- **"Ese tamaño es demasiado pequeño"**: algún tramo entre fotogramas clave ya supera el límite. Usa al menos el valor que indica el mensaje.
- **"No se pudo respetar el tamaño máximo"**: prueba con un tamaño mayor.
- **Carpeta `.recortador-...` en el destino**: es temporal. Si quedó tras un cierre forzado, puedes borrarla con la aplicación cerrada.

Para trabajar en el código, consulta [docs/DESARROLLO.md](docs/DESARROLLO.md).
