"""Punto de entrada y coordinación de la interfaz del reproductor."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import sounddevice as sd
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Footer, OptionList, Static

from archivos_audio import decodificar_archivo, listar_pistas
from bluetooth_mode import BluetoothModeError, set_bluetooth_sink_mode
from cd_audio import iniciar_lectura_pista, leer_indice
from configuracion import CD, COLCHON, FREC
from widgets_audio import Espectro, Explorador


# * APLICACIÓN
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

    # * Estado compartido entre archivos locales, CD y controles de la interfaz.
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

    # * PANTALLA Y CICLO DE VIDA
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

    # * CD: consulta el índice y convierte sectores en pistas utilizables.
    @work(thread=True)
    def leer_indice(self) -> None:
        try:
            pistas = leer_indice(CD)
        except (OSError, subprocess.TimeoutExpired):
            pistas = {}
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
        destino = memoryview(datos).cast("B")
        hechos = 0
        try:
            proceso = iniciar_lectura_pista(pista, CD)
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
        try:
            datos = decodificar_archivo(ruta)
        except (OSError, subprocess.CalledProcessError):
            self.call_from_thread(self.notify, "No pude abrir ese archivo (¿ffmpeg?)",severity="error")
            return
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
        pistas = listar_pistas(self.ruta.parent)
        if self.ruta in pistas:
            self.cargar(pistas[(pistas.index(self.ruta) + paso) % len(pistas)])


# * ARRANQUE
# Usa la carpeta recibida como argumento o la carpeta personal si no se indicó una.
if __name__ == "__main__":
    carpeta = sys.argv[1] if len(sys.argv) > 1 else str(Path.home())
    Reproductor(carpeta).run()
