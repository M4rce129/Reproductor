"""Operaciones con archivos de audio locales."""

import subprocess
from pathlib import Path

import numpy as np

from configuracion import AUDIO, FREC


def listar_pistas(carpeta: Path) -> list[Path]:
    """Devuelve archivos de audio visibles en orden alfabético."""
    return sorted(
        ruta
        for ruta in carpeta.iterdir()
        if ruta.suffix.lower() in AUDIO and not ruta.name.startswith(".")
    )


def decodificar_archivo(ruta: Path) -> np.ndarray:
    """Decodifica un archivo a muestras estéreo int16 con ffmpeg."""
    orden = [
        "ffmpeg",
        "-v",
        "quiet",
        "-i",
        str(ruta),
        "-vn",
        "-f",
        "s16le",
        "-ac",
        "2",
        "-ar",
        str(FREC),
        "-",
    ]
    crudo = subprocess.run(
        orden,
        capture_output=True,
        check=True,
        stdin=subprocess.DEVNULL,
    ).stdout
    return np.frombuffer(crudo, dtype=np.int16).reshape(-1, 2)
