"""Ajustes compartidos del reproductor y configuración opcional de ALSA."""

import ctypes


FREC = 44100
CD = "/dev/sr0"
COLCHON = 5 * FREC
AUDIO = {".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".wma"}


_MANEJADOR_ALSA = ctypes.CFUNCTYPE(
    None,
    ctypes.c_char_p,
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_int,
    ctypes.c_char_p,
)


def _ignorar_aviso_alsa(*_argumentos) -> None:
    pass


_CALLBACK_ALSA = _MANEJADOR_ALSA(_ignorar_aviso_alsa)
try:
    ctypes.CDLL("libasound.so.2").snd_lib_error_set_handler(_CALLBACK_ALSA)
except (OSError, AttributeError):
    pass
