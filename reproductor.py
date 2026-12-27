"""Reproductor de música en terminal.  Uso: python reproductor.py [carpeta]"""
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

FREC = 44100
AUDIO = {".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".wma"}


class Explorador(DirectoryTree):
    def filter_paths(self, paths):
        # Mantiene visibles las carpetas para navegar, pero oculta archivos no reproducibles.
        return [p for p in paths if not p.name.startswith(".")
                and (p.is_dir() or p.suffix.lower() in AUDIO)]


class Espectro(Widget):
    niveles = None

    def actualizar(self, muestras) -> None:
        ancho = max(1, self.content_size.width // 2)
        nuevos = np.zeros(ancho)
        if muestras is not None and len(muestras) == 4096:
            # Agrupa la FFT en bandas logaritmicas para representar mejor las frecuencias graves.
            mono = muestras.mean(axis=1) / 32768
            fft = np.abs(np.fft.rfft(mono * np.hanning(4096))) / 1024
            bordes = np.geomspace(40, 16000, ancho + 1) * 4096 / FREC
            for i in range(ancho):
                a = int(bordes[i])
                b = max(a + 1, int(bordes[i + 1]))
                db = 20 * np.log10(fft[a:b].max() + 1e-9)
                nuevos[i] = np.clip((db + 60) / 60, 0, 1)
        if self.niveles is None or len(self.niveles) != ancho:
            self.niveles = np.zeros(ancho)
        # las barras suben al instante y bajan suavemente
        self.niveles = np.maximum(nuevos, self.niveles * 0.85)
        self.refresh()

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
            color = "bright_white" if parte > 0.75 else "bright_cyan" if parte > 0.4 else "blue"
            texto.append(linea + ("\n" if fila else ""), style=color)
        return texto


class Reproductor(App):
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
    #botones { height: 3; }
    Button { min-width: 6; width: 1fr; border: round ansi_cyan; height: 3; }
    """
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

    def __init__(self, carpeta: str) -> None:
        super().__init__()
        ruta_carpeta = Path(carpeta).expanduser()
        self.carpeta = str(ruta_carpeta if ruta_carpeta.is_dir() else Path.home())
        self.datos = None
        self.pos = 0
        self.pausado = False
        self.volumen = 0.8
        self.ruta = None
        self.peticion = 0
        self.stream = None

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

    def on_mount(self) -> None:
        self.theme = "ansi-dark"
        self.query_one("#controles").border_title = "Controles"
        self.query_one(Explorador).border_title = "Archivos"
        self.query_one(Espectro).border_title = "Espectro"
        self.query_one(Explorador).focus()
        try:
            self.stream = sd.OutputStream(samplerate=FREC, channels=2, dtype="float32",
                                          callback=self.sonar)
            self.stream.start()
        except (OSError, sd.PortAudioError) as error:
            self.notify(
                f"No pude abrir el dispositivo de audio: {error}",
                severity="error",
                timeout=10,
            )
        self.set_interval(1 / 20, self.tic)

    def on_unmount(self) -> None:
        if self.stream:
            self.stream.close()

    def sonar(self, salida, frames, tiempo, estado) -> None:
        # PortAudio solicita bloques en su propio hilo; el silencio inicial evita audio residual.
        salida.fill(0)
        datos = self.datos
        if datos is None or self.pausado:
            return
        trozo = datos[self.pos:self.pos + frames]
        salida[:len(trozo)] = trozo * (self.volumen / 32768)
        self.pos += len(trozo)

    def on_directory_tree_file_selected(self, evento) -> None:
        self.cargar(Path(evento.path))

    def cargar(self, ruta: Path) -> None:
        ruta = ruta.expanduser()
        if not ruta.is_file():
            self.notify("La pista seleccionada ya no existe", severity="error")
            return
        # Cada seleccion incrementa el numero para descartar decodificaciones anteriores tardias.
        self.peticion += 1
        self.datos = None
        self.ruta = ruta
        self.decodificar(ruta, self.peticion)

    @work(thread=True)
    def decodificar(self, ruta: Path, numero: int) -> None:
        # La decodificacion puede tardar; el worker evita bloquear la interfaz.
        orden = ["ffmpeg", "-v", "quiet", "-i", str(ruta), "-vn",
                 "-f", "s16le", "-ac", "2", "-ar", str(FREC), "-"]
        try:
            resultado = subprocess.run(orden, capture_output=True, check=True,
                                       stdin=subprocess.DEVNULL)
            crudo = resultado.stdout
        except FileNotFoundError:
            self.call_from_thread(
                self.notify,
                "FFmpeg no esta instalado o no esta en PATH",
                severity="error",
                timeout=10,
            )
            return
        except subprocess.CalledProcessError:
            self.call_from_thread(self.notify, "No pude abrir ese archivo (¿ffmpeg?)",
                                  severity="error")
            return
        if not crudo:
            self.call_from_thread(
                self.notify,
                "FFmpeg no produjo datos de audio",
                severity="error",
                timeout=10,
            )
            return
        plano = np.frombuffer(crudo, dtype=np.int16)
        if len(plano) % 2:
            plano = plano[:-1]
        if not len(plano):
            self.call_from_thread(
                self.notify,
                "El archivo no contiene audio compatible",
                severity="error",
                timeout=10,
            )
            return
        # FFmpeg entrega muestras intercaladas izquierda/derecha en PCM de 16 bits.
        datos = plano.reshape(-1, 2)
        self.call_from_thread(self.empezar, datos, numero)

    def empezar(self, datos, numero: int) -> None:
        if numero == self.peticion:  # ignora cargas antiguas
            self.pos = 0
            self.pausado = False
            self.datos = datos

    def tic(self) -> None:
        # Actualiza la informacion y el espectro 20 veces por segundo.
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

    def action_pista(self, paso: int) -> None:
        if not self.ruta:
            return
        pistas = sorted(p for p in self.ruta.parent.iterdir()
                        if p.suffix.lower() in AUDIO and not p.name.startswith("."))
        if pistas and self.ruta in pistas:
            self.cargar(pistas[(pistas.index(self.ruta) + paso) % len(pistas)])


if __name__ == "__main__":
    carpeta = sys.argv[1] if len(sys.argv) > 1 else str(Path.home())
    Reproductor(carpeta).run()
