"""Reproductor de música en terminal.  Uso: python reproductor.py [carpeta]"""
# MAPA DEL ARCHIVO
#   1. Ajustes           -> formatos de audio
#   2. Explorador        -> lista de archivos
#   3. Espectro          -> las barras
#   4. Reproductor: CSS  -> colores y tamaños
#   5. Reproductor: teclas, pantalla, audio y controles
import ctypes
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
from textual.widgets import Button, DirectoryTree, Footer, Static

# ===== 1. AJUSTES =====
# FREC: muestras de audio por segundo. AUDIO: añade aquí más extensiones.
FREC = 44100
AUDIO = {".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".wma"}


# ===== Silenciar avisos (no hace falta tocarlo) =====
# evita que los avisos de ALSA se escriban encima de la interfaz
MANEJADOR = ctypes.CFUNCTYPE(None, ctypes.c_char_p, ctypes.c_int,
                             ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p)
def _callar(*_):
    pass
CALLAR = MANEJADOR(_callar)
try:
    ctypes.CDLL("libasound.so.2").snd_lib_error_set_handler(CALLAR)
except (OSError, AttributeError):
    pass


# ===== 2. EXPLORADOR: muestra carpetas y audios, oculta lo que empieza por "." =====
class Explorador(DirectoryTree):
    ICON_NODE = "▶ "
    ICON_NODE_EXPANDED = "▼ "
    ICON_FILE = "♪ "

    def filter_paths(self, paths):
        return [p for p in paths if not p.name.startswith(".")
                and (p.is_dir() or p.suffix.lower() in AUDIO)]


# ===== 3. ESPECTRO =====
class Espectro(Widget):
    niveles = None

    # Convierte un trozo de audio en alturas de barra (de 0 a 1).
    # "// 2" = cada barra ocupa 2 columnas (barra + hueco).
    def actualizar(self, muestras) -> None:
        ancho = max(1, self.content_size.width // 2)
        nuevos = np.zeros(ancho)
        if muestras is not None and len(muestras) == 4096:
            mono = muestras.mean(axis=1) / 32768
            fft = np.abs(np.fft.rfft(mono * np.hanning(4096))) / 1024
            # rango de frecuencias: de 40 Hz (graves) a 16000 Hz (agudos)
            bordes = np.geomspace(40, 16000, ancho + 1) * 4096 / FREC
            for i in range(ancho):
                a = int(bordes[i])
                b = max(a + 1, int(bordes[i + 1]))
                db = 20 * np.log10(fft[a:b].max() + 1e-9)
                # sensibilidad: si las barras salen bajas, cambia los dos 60 por 70
                nuevos[i] = np.clip((db + 60) / 60, 0, 1)
        if self.niveles is None or len(self.niveles) != ancho:
            self.niveles = np.zeros(ancho)
        # las barras suben al instante y bajan suavemente
        self.niveles = np.maximum(nuevos, self.niveles * 0.85)
        self.refresh()

    # Dibuja las barras fila por fila, de arriba hacia abajo.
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
            # COLORES de las barras: arriba, en medio y abajo
            color = "bright_white" if parte > 0.75 else "bright_cyan" if parte > 0.4 else "blue"
            texto.append(linea + ("\n" if fila else ""), style=color)
        return texto


# ===== 4. APLICACIÓN =====
class Reproductor(App):
    # Aspecto: width = ancho, height = alto, border = tipo y color del borde.
    # "width: 40%" es la columna izquierda. Los comentarios van fuera de las comillas.
    CSS = """
    Screen, Horizontal, Vertical, Static, DirectoryTree, Espectro, Footer, Button {
        background: ansi_default;
    }
    #izquierda { width: 40%; }
    #controles, Explorador, Espectro {
        border: round ansi_blue;
        border-title-color: ansi_bright_cyan;
        padding: 0 1;
    }
    #controles { height: 10; }
    Explorador:focus { border: round ansi_bright_cyan; }
    Espectro { width: 1fr; }
    Explorador > .tree--cursor {
        background: ansi_blue;
        color: ansi_bright_white;
        text-style: bold;
    }
    #botones { height: 3; }
    Button { min-width: 6; width: 1fr; border: round ansi_cyan; height: 3; }
    """
    # TECLAS: Binding("tecla", "acción", "texto de la barra inferior").
    # La acción "pausa" llama a la función action_pausa.
    BINDINGS = [
        Binding("space", "pausa", "Pausa", priority=True),
        Binding("left", "saltar(-5)", "-5s", priority=True),
        Binding("right", "saltar(5)", "+5s", priority=True),
        Binding("n", "pista(1)", "Siguiente"),
        Binding("p", "pista(-1)", "Anterior"),
        Binding("plus,+", "volumen(0.1)", "Vol+"),
        Binding("minus,-", "volumen(-0.1)", "Vol-"),
        Binding("q", "quit", "Salir"),
    ]

    # Estado del reproductor. volumen va de 0.0 a 1.0.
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

    # ===== 5. PANTALLA: el orden aquí es el orden en que aparece =====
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
            yield Espectro()
        yield Footer()

    # Se ejecuta al abrir: títulos, audio y animación (15 veces por segundo).
    def on_mount(self) -> None:
        self.theme = "ansi-dark"
        self.query_one("#controles").border_title = "Controles"
        self.query_one(Explorador).border_title = "Archivos"
        self.query_one(Espectro).border_title = "Espectro"
        self.query_one(Explorador).focus()
        self.stream = sd.OutputStream(samplerate=FREC, channels=2, dtype="float32",
                                      callback=self.sonar,
                                      blocksize=2048, latency="high")
        self.stream.start()
        self.set_interval(1 / 15, self.tic)

    def on_unmount(self) -> None:
        if self.stream:
            self.stream.close()

    # AUDIO: la tarjeta de sonido pide el siguiente trozo. No pongas cosas lentas aquí.
    def sonar(self, salida, frames, tiempo, estado) -> None:
        salida.fill(0)
        datos = self.datos
        if datos is None or self.pausado:
            return
        trozo = datos[self.pos:self.pos + frames]
        salida[:len(trozo)] = trozo * (self.volumen / 32768)
        self.pos += len(trozo)

    # Al pulsar Enter sobre un archivo.
    def on_directory_tree_file_selected(self, evento) -> None:
        self.cargar(Path(evento.path))

    def cargar(self, ruta: Path) -> None:
        self.peticion += 1
        self.datos = None
        self.ruta = ruta
        self.query_one("#info", Static).update(f"{ruta.name}\nCargando…")
        self.decodificar(ruta, self.peticion)

    # ffmpeg convierte el archivo a audio crudo, en segundo plano.
    @work(thread=True)
    def decodificar(self, ruta: Path, numero: int) -> None:
        orden = ["ffmpeg", "-v", "quiet", "-i", str(ruta), "-vn",
                 "-f", "s16le", "-ac", "2", "-ar", str(FREC), "-"]
        try:
            crudo = subprocess.run(orden, capture_output=True, check=True,
                                   stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.CalledProcessError):
            self.call_from_thread(self.notify, "No pude abrir ese archivo (¿ffmpeg?)",
                                  severity="error")
            return
        datos = np.frombuffer(crudo, dtype=np.int16).reshape(-1, 2)
        self.call_from_thread(self.empezar, datos, numero)

    def empezar(self, datos, numero: int) -> None:
        if numero == self.peticion:  # ignora cargas antiguas
            self.pos = 0
            self.pausado = False
            self.datos = datos

    # Actualiza el texto de Controles y las barras.
    # Al terminar una canción pasa a la siguiente.
    def tic(self) -> None:
        datos = self.datos
        muestras = None
        if datos is not None:
            if self.pos >= len(datos):
                self.action_pista(1)
                return
            if not self.pausado:
                muestras = datos[self.pos:self.pos + 4096]
            reloj = lambda n: "{}:{:02}".format(*divmod(int(n / FREC), 60))
            hecho = int(20 * self.pos / max(1, len(datos)))
            estado = "⏸ Pausa" if self.pausado else "▶ Sonando"
            self.query_one("#info", Static).update(
                f"{self.ruta.name}\n{estado}\n"
                f"{'━' * hecho}{'─' * (20 - hecho)}\n"
                f"{reloj(self.pos)} / {reloj(len(datos))}   Vol {round(self.volumen * 100)}%"
            )
        self.query_one(Espectro).actualizar(muestras)

    # Botones y acciones de las teclas.
    def on_button_pressed(self, evento: Button.Pressed) -> None:
        if evento.button.id == "pausa":
            self.action_pausa()
        else:
            self.action_pista(1 if evento.button.id == "sig" else -1)

    def action_pausa(self) -> None:
        self.pausado = not self.pausado

    def action_saltar(self, segundos: int) -> None:
        if self.datos is not None:
            self.pos = max(0, min(len(self.datos), self.pos + segundos * FREC))

    def action_volumen(self, cambio: float) -> None:
        self.volumen = max(0.0, min(1.0, self.volumen + cambio))

    # paso = 1 siguiente, -1 anterior (orden alfabético de la carpeta).
    def action_pista(self, paso: int) -> None:
        if not self.ruta:
            return
        pistas = sorted(p for p in self.ruta.parent.iterdir()
                        if p.suffix.lower() in AUDIO and not p.name.startswith("."))
        if self.ruta in pistas:
            self.cargar(pistas[(pistas.index(self.ruta) + paso) % len(pistas)])


# ===== ARRANQUE: usa la carpeta que escribas o, si no, tu carpeta personal =====
if __name__ == "__main__":
    carpeta = sys.argv[1] if len(sys.argv) > 1 else str(Path.home())
    Reproductor(carpeta).run()
