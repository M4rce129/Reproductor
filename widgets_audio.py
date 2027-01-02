"""Widgets del explorador de audio y del espectro."""

import numpy as np
from rich.text import Text
from textual.widget import Widget
from textual.widgets import DirectoryTree

from configuracion import AUDIO, FREC


class Explorador(DirectoryTree):
    """Árbol de carpetas que solo muestra archivos de audio admitidos."""

    ICON_NODE = "▶ "
    ICON_NODE_EXPANDED = "▼ "
    ICON_FILE = "♪ "

    def filter_paths(self, paths):
        return [
            ruta
            for ruta in paths
            if not ruta.name.startswith(".")
            and (ruta.is_dir() or ruta.suffix.lower() in AUDIO)
        ]


class Espectro(Widget):
    """Visualiza los niveles de frecuencia del audio que se está reproduciendo."""

    niveles = None

    def actualizar(self, muestras) -> None:
        ancho = max(1, self.content_size.width // 2)
        nuevos = np.zeros(ancho)
        if muestras is not None and len(muestras) == 4096:
            mono = muestras.mean(axis=1) / 32768
            fft = np.abs(np.fft.rfft(mono * np.hanning(4096))) / 1024
            bordes = np.geomspace(40, 16000, ancho + 1) * 4096 / FREC
            for i in range(ancho):
                inicio = int(bordes[i])
                fin = max(inicio + 1, int(bordes[i + 1]))
                db = 20 * np.log10(fft[inicio:fin].max() + 1e-9)
                nuevos[i] = np.clip((db + 60) / 60, 0, 1)
        if self.niveles is None or len(self.niveles) != ancho:
            self.niveles = np.zeros(ancho)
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
            color = (
                #* colores del Espectrograma original
                #"bright_white" --- estilo de color original
                "blue"
                if parte > 0.75
                #else "bright_cyan" --- estilo de color original
                else "blue "
                if parte > 0.4
                else "blue"
            )
            texto.append(linea + ("\n" if fila else ""), style=color)
        return texto
