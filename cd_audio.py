"""Lectura del índice y las pistas de un CD de audio con cdparanoia."""

import re
import subprocess

from configuracion import CD


def interpretar_indice(salida: str) -> dict[int, int]:
    """Extrae el número y los sectores de cada pista del informe de cdparanoia."""
    return {
        int(numero): int(sectores)
        for numero, sectores in re.findall(
            r"^\s*(\d+)\.\s+(\d+)\s+\[",
            salida,
            re.MULTILINE,
        )
    }


def leer_indice(dispositivo: str = CD) -> dict[int, int]:
    """Consulta el CD y devuelve sus pistas como número -> sectores."""
    resultado = subprocess.run(
        ["cdparanoia", "-Q", "-d", dispositivo],
        capture_output=True,
        text=True,
        timeout=60,
        stdin=subprocess.DEVNULL,
    )
    return interpretar_indice(resultado.stderr)


def iniciar_lectura_pista(pista: int, dispositivo: str = CD):
    """Inicia cdparanoia y devuelve el proceso que produce PCM estéreo."""
    orden = [
        "cdparanoia",
        "-q",
        "-Z",
        "-d",
        dispositivo,
        "-r",
        str(pista),
        "-",
    ]
    return subprocess.Popen(
        orden,
        stdout=subprocess.PIPE,
        bufsize=0,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )
