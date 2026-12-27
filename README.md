# Reproductor de musica en terminal

Reproductor TUI para Debian Linux de 32 bits. Permite explorar una carpeta,
reproducir archivos de audio y mostrar un espectro mientras suena la musica.

## Requisitos

- Debian Linux para arquitectura 32 bits (`i386`)
- Python 3
- FFmpeg
- Dispositivo de salida de audio compatible con ALSA o PulseAudio

## Preparacion en Debian 32 bits

Instalar Python y el software del sistema:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip ffmpeg \
  python3-numpy python3-sounddevice python3-rich python3-textual
```

Si el paquete `python3-textual` no existe en la version de Debian instalada,
instalarlo dentro del entorno virtual con pip:

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
```

En Debian puede ser necesario instalar tambien PortAudio:

```bash
sudo apt install -y libportaudio2
```

Comprobar la arquitectura y el entorno:

```bash
uname -m
.venv/bin/python --version
.venv/bin/python -c "import numpy, sounddevice, rich, textual; print('Dependencias OK')"
```

La salida de `uname -m` debe ser `i386` o `i686` en un sistema Debian 32 bits.

## Ejecucion

Desde la carpeta del repositorio:

```bash
.venv/bin/python reproductor.py
```

Para abrir una carpeta diferente:

```bash
.venv/bin/python reproductor.py /ruta/a/la/musica
```

Controles:

| Tecla | Accion |
| --- | --- |
| Espacio | Pausar o continuar |
| Flecha izquierda | Retroceder 5 segundos |
| Flecha derecha | Avanzar 5 segundos |
| `n` | Siguiente pista |
| `p` | Pista anterior |
| `+` | Subir volumen |
| `-` | Bajar volumen |
| `q` | Salir |

Tambien se pueden usar los botones mostrados en la interfaz.

## Diagnostico

Si aparece `ModuleNotFoundError`, comprobar las dependencias y volver a crear
el entorno virtual:

```bash
rm -rf .venv
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
```

Si aparece `No pude abrir ese archivo`, comprobar FFmpeg:

```bash
ffmpeg -version
ffprobe /ruta/al/audio
```

Si no se escucha audio, comprobar el dispositivo predeterminado y las
permisiones:

```bash
python3 -c "import sounddevice as sd; print(sd.query_devices())"
```

Formatos admitidos: MP3, FLAC, WAV, OGG, Opus, M4A, AAC y WMA.
