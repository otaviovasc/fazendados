"""Leitura provisória da régua do frasco.

O módulo trabalha em kg, a unidade impressa na foto. Ele não converte kg para
litros e não publica medições. A calibração é um arquivo de configuração
explicitamente conferido em bancada. Uma borda ambígua retorna ``None``.
"""
from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path


class GaugeError(ValueError):
    pass


@dataclass(frozen=True)
class Calibration:
    """Mapeamento piecewise entre coordenada vertical e escala impressa."""

    anchors: tuple[tuple[float, float], ...]
    unit: str
    roi: tuple[int, int, int, int]
    version: str
    status: str

    @classmethod
    def from_dict(cls, value: dict) -> "Calibration":
        if not isinstance(value, dict) or not (value.get("validated") is True or value.get("provisional") is True):
            raise GaugeError("calibração não validada")
        unit = value.get("unit")
        if unit != "kg":
            raise GaugeError("a régua deve declarar kg")
        roi = value.get("roi")
        if not isinstance(roi, list) or len(roi) != 4 or not all(type(v) is int for v in roi):
            raise GaugeError("ROI inválida")
        x, y, width, height = roi
        if x < 0 or y < 0 or width < 20 or height < 20:
            raise GaugeError("ROI fora da imagem")
        raw = value.get("anchors")
        if not isinstance(raw, list) or len(raw) < 2:
            raise GaugeError("informe ao menos duas marcas conferidas")
        anchors = tuple((float(point[0]), float(point[1])) for point in raw if isinstance(point, list) and len(point) == 2)
        if len(anchors) != len(raw) or any(not math.isfinite(a) or not math.isfinite(b) for a, b in anchors):
            raise GaugeError("marcas inválidas")
        if any(anchors[index][0] >= anchors[index + 1][0] for index in range(len(anchors) - 1)):
            raise GaugeError("coordenadas precisam crescer de cima para baixo")
        if any(anchors[index][1] <= anchors[index + 1][1] for index in range(len(anchors) - 1)):
            raise GaugeError("valores kg precisam diminuir para baixo")
        status = "validada" if value.get("validated") is True else "provisoria"
        return cls(anchors, unit, (x, y, width, height), str(value.get("version", "manual-1")), status)

    def value_at(self, y: float) -> float | None:
        points = self.anchors
        if y < points[0][0] or y > points[-1][0]:
            return None
        for (top_y, top_value), (bottom_y, bottom_value) in zip(points, points[1:]):
            if top_y <= y <= bottom_y:
                portion = (y - top_y) / (bottom_y - top_y)
                return round(top_value + portion * (bottom_value - top_value), 1)
        return None

    def as_dict(self) -> dict:
        return {"validated": self.status == "validada", "provisional": self.status == "provisoria",
                "version": self.version, "unit": self.unit,
                "roi": list(self.roi), "anchors": [list(point) for point in self.anchors]}


def load_calibration(path: str | Path) -> Calibration:
    try:
        return Calibration.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
    except OSError as error:
        raise GaugeError("arquivo de calibração indisponível") from error
    except json.JSONDecodeError as error:
        raise GaugeError("arquivo de calibração inválido") from error


def read_gray(path: str | Path, *, width: int = 480, height: int = 640) -> tuple[bytes, int, int]:
    """Decodifica somente pixels reduzidos, sem persistir uma cópia da foto."""
    command = ["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={width}:{height}",
               "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    try:
        result = subprocess.run(command, check=True, capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as error:
        raise GaugeError("não foi possível decodificar a imagem") from error
    expected = width * height
    if len(result.stdout) != expected:
        raise GaugeError("imagem incompleta")
    return result.stdout, width, height


def _row_means(pixels: bytes, width: int, x: int, y: int, crop_width: int, crop_height: int) -> list[float]:
    values = []
    for row in range(y, y + crop_height):
        start = row * width + x
        values.append(sum(pixels[start:start + crop_width]) / crop_width)
    return values


def find_liquid_boundary(pixels: bytes, width: int, height: int, calibration: Calibration,
                        *, foam_band: int = 12) -> dict | None:
    """Procura uma transição estável de luminância dentro da ROI.

    Espuma cria várias transições próximas. Nesse caso o resultado é uma
    lacuna de evidência, nunca uma leitura escolhida arbitrariamente.
    """
    x, y, crop_width, crop_height = calibration.roi
    if x + crop_width > width or y + crop_height > height:
        raise GaugeError("ROI não cabe na imagem")
    means = _row_means(pixels, width, x, y, crop_width, crop_height)
    candidates = sorted(((abs(means[index + 1] - means[index]), y + index + 0.5)
                         for index in range(len(means) - 1)), reverse=True)
    if not candidates or candidates[0][0] < 8:
        return None
    strongest, boundary = candidates[0]
    nearby = [value for strength, value in candidates[1:] if abs(value - boundary) <= foam_band and strength >= strongest * 0.55]
    if nearby:
        return {"status": "lacuna", "reason": "espuma_ou_borda_ambigua", "unit": calibration.unit,
                "candidate_count": len(nearby) + 1}
    value = calibration.value_at(boundary)
    if value is None:
        return {"status": "lacuna", "reason": "fora_da_escala", "unit": calibration.unit}
    confidence = min(0.99, max(0.05, (strongest - 8) / 70))
    return {"status": "provisorio", "value": value, "unit": calibration.unit, "scale_max": calibration.anchors[0][1],
            "boundary_y": round(boundary, 2), "confidence": round(confidence, 2),
            "reason": "borda_liquido_provisoria", "calibration_status": calibration.status}


def read_photo(path: str | Path, calibration: Calibration) -> dict:
    pixels, width, height = read_gray(path)
    result = find_liquid_boundary(pixels, width, height, calibration)
    return result or {"status": "lacuna", "reason": "borda_nao_detectada", "unit": calibration.unit}
