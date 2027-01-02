import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from archivos_audio import decodificar_archivo, listar_pistas
from cd_audio import interpretar_indice


class AudioFileTests(unittest.TestCase):
    def test_lists_visible_audio_files_in_alphabetical_order(self):
        with tempfile.TemporaryDirectory() as directorio:
            carpeta = Path(directorio)
            for nombre in ("zeta.ogg", "alfa.MP3", ".oculto.wav", "not-audio.txt"):
                (carpeta / nombre).touch()

            self.assertEqual(
                [ruta.name for ruta in listar_pistas(carpeta)],
                ["alfa.MP3", "zeta.ogg"],
            )

    @patch("archivos_audio.subprocess.run")
    def test_decodes_raw_stereo_int16_samples(self, run):
        pcm = np.array([1, -1, 2, -2], dtype=np.int16).tobytes()
        run.return_value.stdout = pcm

        datos = decodificar_archivo(Path("prueba.wav"))

        np.testing.assert_array_equal(datos, [[1, -1], [2, -2]])
        self.assertIn("ffmpeg", run.call_args.args[0][0])


class CdAudioTests(unittest.TestCase):
    def test_parses_track_numbers_and_sector_lengths(self):
        salida = """
        1.  12345 [00:02.00] track one
        2.  67890 [00:04.00] track two
        """

        self.assertEqual(interpretar_indice(salida), {1: 12345, 2: 67890})


if __name__ == "__main__":
    unittest.main()
