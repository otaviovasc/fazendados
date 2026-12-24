import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from . import leitor

# Frasco cônico sintético em 1280×720: a altura cresce com a raiz cúbica dos kg.
Y = lambda kg: 1110 - 300 * np.cbrt(kg + 7)


def scene(kg, foam=0, dx=0):
    rng = np.random.default_rng(1)
    image = np.full((720, 1280, 3), (60, 70, 65), np.uint8)
    cv2.fillPoly(image, [np.array([[560, 90], [760, 90], [700, 560], [620, 560]])], (150, 175, 170))
    if kg:
        level = round(Y(kg))
        for top, bottom, color in ((level - foam, level, (178, 190, 196)), (level, 560, (225, 238, 242))):
            band = np.zeros(image.shape[:2], np.uint8)
            cv2.fillPoly(band, [np.array([[560, 90], [760, 90], [700, 560], [620, 560]])], 255)
            band[:max(0, top)] = 0
            band[bottom:] = 0
            image[band > 0] = color
    for tick in range(2, 31):  # Régua impressa do lado de fora do centro.
        y = round(Y(tick))
        cv2.line(image, (705, y), (725, y), (20, 20, 20), 1)
        cv2.putText(image, str(tick), (730, y + 4), 0, .32, (20, 20, 20), 1)
    image = np.roll(image, dx, axis=1)
    return np.clip(image + rng.normal(0, 4, image.shape), 0, 255).astype(np.uint8)


def marks(*kgs):
    return {"marks": [{"kg": kg, "x": 705 / 1280, "y": float(Y(kg)) / 720} for kg in kgs],
            "center": {"x": 660 / 1280, "y": 330 / 720}}


class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.scale = leitor.Scale.parse(marks(30, 15, 5), scene(12))

    def test_le_o_liquido_e_ignora_a_espuma(self):
        for kg, foam in ((8, 0), (13, 25), (22, 40)):
            result = leitor.read([scene(kg, foam)], self.scale)
            self.assertEqual((result["status"], result["unit"]), ("provisorio", "kg"))
            self.assertAlmostEqual(result["value"], kg, delta=.5)

    def test_acompanha_a_camera_que_mexeu_um_pouco(self):
        result = leitor.read([scene(13, 0, dx=25)], self.scale)
        self.assertTrue(result["tracked"])
        self.assertAlmostEqual(result["value"], 13, delta=.6)

    def test_frasco_vazio_ou_camera_fora_do_lugar_eh_lacuna(self):
        self.assertEqual(leitor.read([scene(0)], self.scale)["status"], "lacuna")
        wall = np.full((720, 1280, 3), 120, np.uint8)
        self.assertEqual(leitor.read([wall], self.scale)["reason"], "camera_mexeu")

    def test_marcas_invalidas_sao_recusadas(self):
        for bad in (marks(30, 15), {"marks": [], "center": {"x": .5, "y": .5}}, {}, marks(30, 29, 28),
                    marks(30, 15, 5) | {"rotation": 45}):
            with self.assertRaises(leitor.ScaleError):
                leitor.Scale.parse(bad)

    def test_regua_guardada_e_recarregada(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            self.assertIsNone(leitor.load(data, "T1"))
            leitor.save(data, "T1", self.scale, cv2.imencode(".jpg", scene(12))[1].tobytes())
            loaded = leitor.load(data, "T1")
            self.assertEqual(loaded.marks, self.scale.marks)
            self.assertEqual((data / "regua-T1.json").stat().st_mode & 0o777, 0o600)

    def test_webcam_deitada_eh_endireitada(self):
        jpeg = cv2.imencode(".jpg", scene(12))[1].tobytes()
        self.assertEqual(leitor.decode(leitor.rotate(jpeg, 90)).shape[:2], (1280, 720))


if __name__ == "__main__":
    unittest.main()
