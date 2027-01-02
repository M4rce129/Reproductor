"""Reproductor de música en terminal.  Uso: python reproductor.py [carpeta]"""
# * MAPA DEL ARCHIVO
#   1. Ajustes           -> formatos de audio
#   2. Explorador        -> lista de archivos
#   3. Espectro          -> las barras
#   4. Reproductor: CSS  -> colores y tamaños
#   5. Reproductor: teclas, pantalla, audio y controles
import ctypes
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import sounddevice as sd
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widget import Widget
from textual.widgets import Button, DirectoryTree, Footer, OptionList, Static

from bluetooth_mode import BluetoothModeError, set_bluetooth_sink_mode

# * 1. AJUSTES
# FREC define la frecuencia de salida y AUDIO contiene las extensiones admitidas.
FREC = 44100
# ? Permitir seleccionar una unidad de CD cuando el sistema tenga varias.
CD = "/dev/sr0"
# TODO: Convertir el colchón configurable y validar su valor.
COLCHON = 5 * FREC
AUDIO = {".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".wma"}


# * SILENCIAR AVISOS DE ALSA
# ! Esta llamada solo está disponible en Linux y se omite de forma segura en otros sistemas.
MANEJADOR = ctypes.CFUNCTYPE(None, ctypes.c_char_p, ctypes.c_int,ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p)
def _callar(*_):
    pass
CALLAR = MANEJADOR(_callar)
try:
    ctypes.CDLL("libasound.so.2").snd_lib_error_set_handler(CALLAR)
except (OSError, AttributeError):
    pass


# * 2. EXPLORADOR
# Oculta elementos privados y muestra solo carpetas y formatos de audio admitidos.
class Explorador(DirectoryTree):
    ICON_NODE = "▶ "
    ICON_NODE_EXPANDED = "▼ "
    ICON_FILE = "♪ "

    def filter_paths(self, paths):
        return [p for p in paths if not p.name.startswith(".")
                and (p.is_dir() or p.suffix.lower() in AUDIO)]


# * 3. ESPECTRO
class Espectro(Widget):
    niveles = None

    # * Convierte una ventana de audio en alturas normalizadas de 0 a 1.
    def actualizar(self, muestras) -> None:
        ancho = max(1, self.content_size.width // 2)
        nuevos = np.zeros(ancho)
        if muestras is not None and len(muestras) == 4096:
            mono = muestras.mean(axis=1) / 32768
            fft = np.abs(np.fft.rfft(mono * np.hanning(4096))) / 1024
            # Las barras distribuyen 40 Hz a 16 kHz entre las columnas disponibles.
            bordes = np.geomspace(40, 16000, ancho + 1) * 4096 / FREC
            for i in range(ancho):
                a = int(bordes[i])
                b = max(a + 1, int(bordes[i + 1]))
                db = 20 * np.log10(fft[a:b].max() + 1e-9)
                # TODO: Exponer la sensibilidad del espectro como ajuste configurable.
                nuevos[i] = np.clip((db + 60) / 60, 0, 1)
        if self.niveles is None or len(self.niveles) != ancho:
            self.niveles = np.zeros(ancho)
        # Las barras alcanzan su máximo inmediatamente y bajan suavemente.
        self.niveles = np.maximum(nuevos, self.niveles * 0.85)
        self.refresh()

    # * Dibuja las barras de arriba hacia abajo.
    def render(self) -> Text:
        alto = self.content_size.height
        texto = Text(no_wrap=True)
        if self.niveles is None:
            return texto
        for fila in range(alto - 1, -1, -1):
            linea = ""
            for nivel in self.niveles:
                relleno = int(np.clip(nivel * alto - fila, 0, 1) * 8)
                linea += " ▁▂▃▄▅▆▇█"[relleno] + " "
            parte = fila / max(1, alto)
            # Los colores representan intensidad alta, media y baja.
            color = "bright_white" if parte > 0.75 else "bright_cyan" if parte > 0.4 else "blue"
            texto.append(linea + ("\n" if fila else ""), style=color)
        return texto


# * 4. APLICACIÓN
class Reproductor(App):
    # ! Las propiedades CSS son Textual CSS; no añadir comentarios dentro del bloque CSS.
    CSS = """
    Screen, Horizontal, Vertical, Static, DirectoryTree, Espectro, Footer, Button {
        background: ansi_default;
    }
    #izquierda { width: 40%; }
    #controles, Explorador, OptionList, Espectro {
        border: round ansi_blue;
        border-title-color: ansi_bright_cyan;
        padding: 0 1;
    }
    #controles { height: 10; }
    Explorador:focus { border: round ansi_bright_cyan; }
    Espectro { width: 1fr; }
    OptionList { display: none; }
    OptionList > .option-list--option-highlighted {
        background: ansi_blue;
        color: ansi_bright_white;
    }
    Explorador > .tree--cursor {
        background: ansi_blue;
        color: ansi_bright_white;
        text-style: bold;
    }
    #botones { height: 3; }
    Button { min-width: 6; width: 1fr; border: round ansi_cyan; height: 3; }
    """
    # * Asociaciones de teclado; el texto final aparece en la barra inferior.
    BINDINGS = [
        Binding("space", "pausa", "Pausa", priority=True),
        Binding("left", "saltar(-5)", "-5s", priority=True),
        Binding("right", "saltar(5)", "+5s", priority=True),
        Binding("n", "pista(1)", "Siguiente"),
        Binding("p", "pista(-1)", "Anterior"),
        Binding("plus,+", "volumen(0.1)", "Vol+"),
        Binding("minus,-", "volumen(-0.1)", "Vol-"),
        Binding("b", "bluetooth", "Bluetooth"),
        Binding("c", "ver_cd", "CD"),
        Binding("h", "ver_archivos", "Archivos"),
        Binding("q", "quit", "Salir"),
    ]

    # * Estado compartido entre archivos locales y pistas de CD.
    def __init__(self, carpeta: str) -> None:
        super().__init__()
        self.carpeta = carpeta
        self.datos = None
        self.pos = 0
        self.pausado = False
        self.volumen = 0.8
        self.ruta = None
        self.peticion = 0
        self.stream = None
        # ! Estado específico de reproducción por CD.
        self.titulo = ""
        self.pistas_cd = {}       # Número de pista -> cantidad de sectores.
        self.pista_cd = None      # Pista activa; None indica reproducción desde archivo.
        self.leidos = 0           # Cantidad de muestras disponibles para reproducir.
        self.llenando = False     # Indica que se espera el relleno del búfer.
        self.proceso = None       # Referencia al proceso activo de cdparanoia.
        self.bluetooth_activo = False
        self.bluetooth_cambiando = False

    # * 5. PANTALLA
    def compose(self) -> ComposeResult:
        with Horizontal():
            with Vertical(id="izquierda"):
                with Vertical(id="controles"):
                    yield Static("Elige una canción y pulsa Enter", id="info", markup=False)
                    with Horizontal(id="botones"):
                        yield Button("<<", id="ant")
                        yield Button("Play/Pausa", id="pausa")
                        yield Button(">>", id="sig")
                yield Explorador(self.carpeta)
                yield OptionList()
            yield Espectro()
        yield Footer()

    # * Inicializa la interfaz, el dispositivo de salida y el temporizador.
    def on_mount(self) -> None:
        self.theme = "ansi-dark"
        self.query_one("#controles").border_title = "Controles"
        self.query_one(Explorador).border_title = "Archivos"
        self.query_one(Espectro).border_title = "Espectro"
        self.query_one(OptionList).border_title = "CD"
        self.query_one(Explorador).focus()
        self.stream = sd.OutputStream(samplerate=FREC, channels=2, dtype="float32",callback=self.sonar,blocksize=2048, latency="high")
        self.stream.start()
        self.set_interval(1 / 15, self.tic)

    def on_unmount(self) -> None:
        self.parar_carga()
        if self.bluetooth_activo:
            try:
                set_bluetooth_sink_mode(False)
            except BluetoothModeError as error:
                self.log.error("No se pudo desactivar el modo Bluetooth al salir: %s", error)
        if self.stream:
            self.stream.close()

    # * Activa la visibilidad Bluetooth para emparejar un teléfono como fuente de audio.
    def action_bluetooth(self) -> None:
        if self.bluetooth_cambiando:
            self.notify("Espera a que termine el cambio de Bluetooth.")
            return
        self.bluetooth_cambiando = True
        self.cambiar_modo_bluetooth(not self.bluetooth_activo)

    @work(thread=True)
    def cambiar_modo_bluetooth(self, activar: bool) -> None:
        try:
            set_bluetooth_sink_mode(activar)
        except BluetoothModeError as error:
            self.call_from_thread(self.finalizar_cambio_bluetooth, activar, str(error))
            return
        self.call_from_thread(self.finalizar_cambio_bluetooth, activar, None)

    def finalizar_cambio_bluetooth(self, activar: bool, error: str | None) -> None:
        self.bluetooth_cambiando = False
        if error:
            self.notify(error, severity="error", timeout=10)
            return
        self.bluetooth_activo = activar
        mensaje = (
            "Modo bocina activo. Empareja tu teléfono desde los ajustes Bluetooth."
            if activar
            else "Modo bocina desactivado; el equipo ya no es visible ni acepta nuevos emparejamientos."
        )
        self.notify(mensaje, timeout=8)

    # ! Callback de audio: mantener esta función rápida y sin operaciones bloqueantes.
    def sonar(self, salida, frames, tiempo, estado) -> None:
        salida.fill(0)
        datos = self.datos
        if datos is None or self.pausado or self.llenando:
            return
        fin = min(self.pos + frames, self.leidos)
        if fin < self.pos + frames and self.leidos < len(datos):
            self.llenando = True  # El lector va atrasado: pausa temporalmente el audio.
            return
        trozo = datos[self.pos:fin]
        salida[:len(trozo)] = trozo * (self.volumen / 32768)
        self.pos += len(trozo)

    # * Selección de archivo desde el explorador.
    def on_directory_tree_file_selected(self, evento) -> None:
        self.cargar(Path(evento.path))

    # * Cancela la carga anterior antes de iniciar una nueva reproducción.
    def parar_carga(self) -> None:
        self.peticion += 1
        self.datos = None
        if self.proceso:
            self.proceso.kill()
            self.proceso = None

    def avisar_carga(self) -> None:
        self.query_one("#info", Static).update(f"{self.titulo}\nCargando…")

    def cargar(self, ruta: Path) -> None:
        self.parar_carga()
        self.ruta = ruta
        self.pista_cd = None
        self.titulo = ruta.name
        self.avisar_carga()
        self.decodificar(ruta, self.peticion)

    # * CD DE AUDIO
    def action_ver_cd(self) -> None:
        self.query_one(Explorador).display = False
        lista = self.query_one(OptionList)
        lista.display = True
        lista.clear_options()
        lista.add_option("Leyendo el disco…")
        lista.focus()
        self.leer_indice()

    def action_ver_archivos(self) -> None:
        self.query_one(OptionList).display = False
        self.query_one(Explorador).display = True
        self.query_one(Explorador).focus()

    # * Consulta el índice del CD y convierte los sectores a pistas utilizables.
    @work(thread=True)
    def leer_indice(self) -> None:
        try:
            salida = subprocess.run(["cdparanoia", "-Q", "-d", CD],
                                    capture_output=True, text=True, timeout=60,
                                    stdin=subprocess.DEVNULL).stderr
        except (OSError, subprocess.TimeoutExpired):
            salida = ""
        pistas = {int(n): int(sectores) for n, sectores in re.findall(r"^\s*(\d+)\.\s+(\d+)\s+\[", salida, re.M)}
        self.call_from_thread(self.mostrar_indice, pistas)

    def mostrar_indice(self, pistas) -> None:
        self.pistas_cd = pistas
        lista = self.query_one(OptionList)
        lista.clear_options()
        for numero, sectores in pistas.items():
            minutos, segundos = divmod(sectores // 75, 60)
            lista.add_option(f"♪ Pista {numero:02}   {minutos}:{segundos:02}")
        if pistas:
            lista.highlighted = 0
        else:
            lista.add_option("No pude leer el CD (pulsa c para reintentar)")

    def on_option_list_option_selected(self, evento) -> None:
        numeros = list(self.pistas_cd)
        if evento.option_index < len(numeros):
            self.cargar_pista(numeros[evento.option_index])

    def cargar_pista(self, pista: int) -> None:
        self.parar_carga()
        self.pista_cd = pista
        self.titulo = f"CD - Pista {pista:02}"
        self.avisar_carga()
        # Un sector de CD equivale a 588 muestras estéreo por canal.
        datos = np.zeros((self.pistas_cd[pista] * 588, 2), dtype=np.int16)
        self.pos = 0
        self.leidos = 0
        self.llenando = True
        self.pausado = False
        self.datos = datos
        self.leer_pista(pista, datos, self.peticion)

    # * Rellena el búfer gradualmente para comenzar antes de leer la pista completa.
    # TODO: Hacer configurable -Z y añadir un modo con corrección completa.
    @work(thread=True)
    def leer_pista(self, pista, datos, numero) -> None:
        orden = ["cdparanoia", "-q", "-Z", "-d", CD, "-r", str(pista), "-"]
        destino = memoryview(datos).cast("B")
        hechos = 0
        try:
            proceso = subprocess.Popen(orden, stdout=subprocess.PIPE, bufsize=0,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL)
        except OSError:
            proceso = None
        if proceso:
            if numero == self.peticion:
                self.proceso = proceso
            while numero == self.peticion and hechos < len(destino):
                n = proceso.stdout.readinto(destino[hechos:hechos + 65536])
                if not n:
                    break
                hechos += n
                if numero == self.peticion:
                    self.leidos = hechos // 4  # Cada muestra estéreo ocupa 4 bytes.
            proceso.kill()
            proceso.wait()
        if numero == self.peticion and hechos < len(destino):
            self.call_from_thread(self.lectura_cortada, hechos // 4, numero)

    def lectura_cortada(self, muestras, numero) -> None:
        if numero != self.peticion:
            return
        self.datos = self.datos[:muestras] if muestras else None
        if not muestras:
            self.query_one("#info", Static).update("No pude leer la pista")

    # * Decodifica archivos locales con ffmpeg en un hilo secundario.
    @work(thread=True)
    def decodificar(self, ruta: Path, numero: int) -> None:
        orden = ["ffmpeg", "-v", "quiet", "-i", str(ruta), "-vn","-f", "s16le", "-ac", "2", "-ar", str(FREC), "-"]
        try:
            crudo = subprocess.run(orden, capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.CalledProcessError):
            self.call_from_thread(self.notify, "No pude abrir ese archivo (¿ffmpeg?)",severity="error")
            return
        datos = np.frombuffer(crudo, dtype=np.int16).reshape(-1, 2)
        self.call_from_thread(self.empezar, datos, numero)

    def empezar(self, datos, numero: int) -> None:
        if numero == self.peticion:  # ignora cargas antiguas
            self.pos = 0
            self.leidos = len(datos)
            self.llenando = False
            self.pausado = False
            self.datos = datos

    # * Actualiza el panel de estado y avanza a la pista siguiente al finalizar.
    def tic(self) -> None:
        datos = self.datos
        muestras = None
        if datos is not None:
            if self.pos >= len(datos):
                self.action_pista(1)
                return
            # Finaliza la espera cuando el búfer supera el colchón configurado.
            if self.llenando and self.leidos >= min(len(datos), self.pos + COLCHON):
                self.llenando = False
            if not self.pausado and not self.llenando:
                muestras = datos[self.pos:self.pos + 4096]
            reloj = lambda n: "{}:{:02}".format(*divmod(int(n / FREC), 60))
            hecho = int(20 * self.pos / max(1, len(datos)))
            estado = ("⏸ Pausa" if self.pausado else"… Leyendo" if self.llenando else "▶ Sonando")
            self.query_one("#info", Static).update(
                f"{self.titulo}\n{estado}\n"
                f"{'━' * hecho}{'─' * (20 - hecho)}\n"
                f"{reloj(self.pos)} / {reloj(len(datos))}   Vol {round(self.volumen * 100)}%"
            )
        self.query_one(Espectro).actualizar(muestras)

    # * Gestiona los botones e inicia acciones de reproducción.
    def on_button_pressed(self, evento: Button.Pressed) -> None:
        if evento.button.id == "pausa":
            self.action_pausa()
        else:
            self.action_pista(1 if evento.button.id == "sig" else -1)

    def action_pausa(self) -> None:
        self.pausado = not self.pausado

    def action_saltar(self, segundos: int) -> None:
        if self.datos is not None:
            # No permite saltar hacia una parte del CD aún no cargada.
            self.pos = max(0, min(self.leidos, self.pos + segundos * FREC))

    def action_volumen(self, cambio: float) -> None:
        self.volumen = max(0.0, min(1.0, self.volumen + cambio))

    # ! Un paso positivo avanza y uno negativo retrocede; los archivos locales se ordenan alfabéticamente.
    def action_pista(self, paso: int) -> None:
        if self.pista_cd is not None:
            numeros = list(self.pistas_cd)
            if self.pista_cd in numeros:
                i = (numeros.index(self.pista_cd) + paso) % len(numeros)
                self.cargar_pista(numeros[i])
            return
        if not self.ruta:
            return
        pistas = sorted(p for p in self.ruta.parent.iterdir()
                        if p.suffix.lower() in AUDIO and not p.name.startswith("."))
        if self.ruta in pistas:
            self.cargar(pistas[(pistas.index(self.ruta) + paso) % len(pistas)])


# * ARRANQUE
# Usa la carpeta recibida como argumento o la carpeta personal si no se indicó una.
if __name__ == "__main__":
    carpeta = sys.argv[1] if len(sys.argv) > 1 else str(Path.home())
    Reproductor(carpeta).run()
