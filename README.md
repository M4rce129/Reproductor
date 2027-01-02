# Reproductor

Reproductor de audio en terminal para Linux. Reproduce archivos de audio y CD
de audio; también puede activar el PC como receptor Bluetooth para enviar el
sonido de un teléfono a las bocinas predeterminadas del equipo.

## Requisitos

Se requiere Python 3.10 o posterior.

### Paquetes del sistema (Debian/Ubuntu)

```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip ffmpeg cdparanoia \
  libportaudio2 bluez pipewire pipewire-pulse wireplumber \
  libspa-0.2-bluetooth
sudo systemctl enable --now bluetooth
```

PipeWire y WirePlumber deben estar activos en la sesión del usuario. En
entornos de escritorio normalmente se inician automáticamente al iniciar
sesión.

### Dependencias de Python

Desde la carpeta del proyecto, crea un entorno e instala los paquetes:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Después de hacer `git pull` en otra computadora

`git pull` descarga el código, pero no instala dependencias. Activa el entorno
virtual de esa computadora y actualiza las bibliotecas de Python:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Los requisitos de Bluetooth son paquetes del sistema, no de `pip`. Instala
`bluez`, `pipewire-pulse`, `wireplumber` y `libspa-0.2-bluetooth` una vez en
cada computadora con Debian/Ubuntu, usando el comando `apt` de arriba. Si el
entorno virtual aún no existe, créalo primero con los pasos de la sección
anterior.

## Iniciar el reproductor

```bash
python reproductor.py [carpeta]
```

## Organización del código

- `reproductor.py`: interfaz Textual y coordinación de la reproducción.
- `configuracion.py`: frecuencia, formatos, lector de CD y ajustes compartidos.
- `archivos_audio.py`: búsqueda y decodificación de archivos locales.
- `cd_audio.py`: consulta del disco e inicio de lectura de pistas.
- `widgets_audio.py`: explorador de archivos y visualizador de espectro.
- `bluetooth_mode.py`: activa y desactiva el modo receptor de BlueZ.
- `tests/`: pruebas automáticas de las funciones independientes.

Atajos principales:

- `B`: activar o desactivar el modo receptor Bluetooth.
- `C`: mostrar las pistas del CD de audio.
- `H`: volver al explorador de archivos.
- `Espacio`: pausar o continuar.

## Usar el PC como bocina Bluetooth

1. Inicia el reproductor y pulsa `B`. Si es necesario, se enciende el adaptador
   y el PC queda visible y emparejable.
2. En el teléfono, abre los ajustes Bluetooth, selecciona el nombre del PC y
   empareja/conecta.
3. PipeWire/WirePlumber reproduce el audio entrante por la salida de audio
   predeterminada del PC. Pausa las pistas locales para no mezclarlas.
4. Pulsa `B` de nuevo para dejar de anunciar el PC y rechazar emparejamientos
   nuevos. Al salir normalmente del reproductor, también se intenta apagar
   este modo.

El sistema recibe y enruta el audio Bluetooth; no pasa por los controles de
volumen ni por el espectro de esta aplicación. Desactivar el modo no desconecta
un teléfono que ya esté conectado: desconéctalo desde los ajustes del sistema
si también quieres cortar esa conexión.

La función requiere BlueZ (`bluetoothctl`) y el complemento Bluetooth de
PipeWire (`libspa-0.2-bluetooth`). WirePlumber habilita el perfil `a2dp_sink`
de forma predeterminada y reproduce la fuente Bluetooth por las bocinas del
sistema. Si el teléfono no encuentra el PC, comprueba que el servicio
`bluetooth` y la sesión PipeWire estén activos, que el adaptador tenga un
controlador y que el sistema permita el emparejamiento.

Documentación: [configuración Bluetooth de WirePlumber](https://pipewire.pages.freedesktop.org/wireplumber/daemon/configuration/bluetooth.html)
y [bluetoothctl de BlueZ](https://manpages.debian.org/bookworm/bluez/bluetoothctl.1.en.html).

## Ejecutar las pruebas

```bash
python -m unittest discover -s tests -v
```
