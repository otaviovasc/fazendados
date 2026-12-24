"""Lê o nível do leite no frasco graduado a partir das fotos da webcam.

A pessoa marca uma vez alguns números impressos e o meio do frasco. Depois, cada
foto é alinhada à foto da marcação pelos traços impressos, e a superfície do
líquido é a primeira borda forte de baixo para cima, ou seja, abaixo da espuma.
O resultado é uma proposta em kg, a unidade impressa. Sem borda clara, é lacuna.
"""
import json
import math
from dataclasses import dataclass, field

import cv2
import numpy as np

WORK_SIZE = 1280
ROTATIONS = {0: None, 90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
TILTS = np.radians(np.arange(-12, 12.1, 1.0))


class ScaleError(ValueError):
    pass


def cone(kgs, ys):
    """Altura de cada kg na imagem. O frasco é um cone: a altura cresce com a raiz cúbica do volume.

    O ajuste usa só as marcas da pessoa e passa exatamente por elas, então serve
    para qualquer tamanho de frasco sem uma tabela fixa por modelo.
    """
    kgs, ys = np.asarray(kgs, float), np.asarray(ys, float)
    order = np.argsort(kgs)
    kgs, ys = kgs[order], ys[order]
    best = None
    for shift in np.concatenate([np.linspace(.5, 40, 80), [50, 60, 80, 100, 200, 400]]):
        base = np.c_[np.ones(len(kgs)), np.cbrt(kgs + shift)]
        fit = np.linalg.lstsq(base, ys, rcond=None)[0]
        error = ((base @ fit - ys) ** 2).sum()
        if best is None or error < best[0]:
            best = error, shift, fit
    _, shift, (start, slope) = best
    curve = lambda kg: start + slope * np.cbrt(np.asarray(kg, float) + shift)
    residual = ys - curve(kgs)
    return lambda kg: curve(kg) + np.interp(kg, kgs, residual)


@dataclass(frozen=True)
class Scale:
    """Marcas em coordenadas 0–1 da foto de referência."""
    marks: tuple  # ((kg, x, y), …), do maior para o menor kg
    center: tuple
    device_id: str | None = None
    rotation: int = 0
    reference: np.ndarray | None = field(default=None, compare=False, repr=False)

    @classmethod
    def parse(cls, value, reference=None):
        try:
            marks = sorted(((float(m["kg"]), float(m["x"]), float(m["y"])) for m in value["marks"]), reverse=True)
            center = float(value["center"]["x"]), float(value["center"]["y"])
        except (KeyError, TypeError, ValueError):
            raise ScaleError("Marque os números da régua e o meio do frasco.") from None
        numbers = [n for mark in marks for n in mark[1:]] + list(center)
        if any(not math.isfinite(n) or not 0 <= n <= 1 for n in numbers) or any(not 0 < m[0] <= 45 for m in marks):
            raise ScaleError("Marca fora da imagem.")
        if len({m[0] for m in marks}) != len(marks) or len(marks) < 3:
            raise ScaleError("Marque pelo menos três números diferentes da régua.")
        if any(a[2] >= b[2] for a, b in zip(marks, marks[1:])):
            raise ScaleError("Os números maiores precisam ficar acima dos menores na imagem.")
        if marks[-1][2] - marks[0][2] < 0.12:
            raise ScaleError("As marcas estão muito juntas. Aproxime a câmera ou use números mais distantes.")
        if value.get("rotation", 0) not in ROTATIONS:
            raise ScaleError("Giro da câmera inválido.")
        return cls(tuple(marks), center, value.get("device_id"), value.get("rotation", 0), reference)

    def as_dict(self):
        return {"marks": [{"kg": kg, "x": x, "y": y} for kg, x, y in self.marks],
                "center": {"x": self.center[0], "y": self.center[1]}, "device_id": self.device_id, "rotation": self.rotation}


def rotate(jpeg, rotation):
    """Webcam presa de lado: endireita a foto antes de mostrar, ler ou guardar."""
    if not rotation:
        return jpeg
    image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return jpeg
    return cv2.imencode(".jpg", cv2.rotate(image, ROTATIONS[rotation]), [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()


def decode(jpeg):
    image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ScaleError("Imagem ilegível.")
    ratio = WORK_SIZE / max(image.shape[:2])
    if ratio != 1:
        image = cv2.resize(image, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA if ratio < 1 else cv2.INTER_LINEAR)
    return image


def _points(scale, shape):
    size = np.array([shape[1], shape[0]], float)
    return np.array([[x, y] for _, x, y in scale.marks]) * size, np.array(scale.center) * size


def align(scale, image):
    """Movimento da foto de referência até a atual, medido só na região do frasco."""
    identity = np.array([[1, 0, 0], [0, 1, 0]], float)
    if scale.reference is None:
        return identity, False
    if scale.reference.shape != image.shape:
        return None, False
    marks, center = _points(scale, image.shape)
    length = np.ptp(marks[:, 1])
    mask = np.zeros(image.shape[:2], np.uint8)
    low, high = np.minimum(marks.min(0), center), np.maximum(marks.max(0), center)
    cv2.rectangle(mask, tuple(int(v) for v in low - [length * .25, length * .15]),
                  tuple(int(v) for v in high + [length * .25, length * .15]), 255, -1)
    before, after = (cv2.cvtColor(i, cv2.COLOR_BGR2GRAY) for i in (scale.reference, image))
    detector = cv2.ORB_create(1500, fastThreshold=8)
    first, a = detector.detectAndCompute(before, mask)
    second, b = detector.detectAndCompute(after, None)
    if a is None or len(first) < 40:
        return identity, False  # Pouco detalhe impresso para acompanhar: vale a posição marcada.
    if b is None or len(second) < 12:
        return None, False
    pairs = [m[0] for m in cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(a, b, k=2)
             if len(m) == 2 and m[0].distance < .8 * m[1].distance]
    if len(pairs) < 12:
        return None, False
    source = np.float32([first[m.queryIdx].pt for m in pairs])
    target = np.float32([second[m.trainIdx].pt for m in pairs])
    matrix, inliers = cv2.estimateAffinePartial2D(source, target, method=cv2.RANSAC, ransacReprojThreshold=4,
                                                  maxIters=4000, confidence=.995)
    if matrix is None or inliers.sum() < max(12, .25 * len(pairs)):
        return None, False
    zoom, angle = math.hypot(*matrix[:, 0]), math.degrees(math.atan2(matrix[1, 0], matrix[0, 0]))
    if not .7 < zoom < 1.4 or abs(angle) > 15:
        return None, False
    return matrix, True


def _table(marks_kg, marks_xy):
    """Posição de cada kg ao longo da régua, passando pelas marcas conferidas.

    Fora das marcas seria adivinhar, e abaixo delas fica a tampa preta do frasco.
    """
    kgs = np.unique(np.concatenate([np.arange(math.ceil(min(marks_kg)), max(marks_kg)), marks_kg]))[::-1]
    ys = cone(marks_kg, marks_xy[:, 1])(kgs)
    line = np.polyfit(marks_xy[:, 1], marks_xy[:, 0], 1)  # A coluna de números é uma reta.
    return kgs, np.c_[np.polyval(line, ys), ys]


def _bands(lab, center, tilt, rows, half):
    """Cor de cada linha inclinada, em cinco faixas ao redor do meio do frasco."""
    offsets = np.linspace(-half, half, 25)
    x = center[0] + offsets[None, :] * math.cos(tilt)
    y = rows[:, None] + offsets[None, :] * math.sin(tilt)
    sample = cv2.remap(lab, np.broadcast_to(x, y.shape).astype(np.float32), y.astype(np.float32),
                       cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return np.median(sample.reshape(len(rows), 5, 5, 3), axis=2)


def _edges(bands, window):
    """Contraste entre as janelas acima e abaixo de cada linha, visto pela maioria das faixas."""
    total = np.concatenate([np.zeros((1, *bands.shape[1:])), np.cumsum(bands, axis=0)])
    index = np.arange(window, len(bands) - window)
    above = (total[index] - total[index - window]) / window
    below = (total[index + window] - total[index]) / window
    strength = np.zeros(len(bands))
    strength[index] = np.median(np.linalg.norm(below - above, axis=2), axis=1)
    return strength


def read(images, scale):
    """Propõe os kg a partir das fotos mais recentes (a última é a que vale)."""
    image = images[-1]
    gap = lambda reason, **extra: {"status": "lacuna", "reason": reason, "unit": "kg"} | extra
    matrix, tracked = align(scale, image)
    if matrix is None:
        return gap("camera_mexeu")
    marks, center = _points(scale, image.shape)
    marks, center = (np.atleast_2d(p) @ matrix[:, :2].T + matrix[:, 2] for p in (marks, center))
    center = center[0]
    kgs, points = _table([m[0] for m in scale.marks], marks)
    height, width = image.shape[:2]
    table = [[round(float(k), 2), round(float(x) / width, 5), round(float(y) / height, 5)] for k, (x, y) in zip(kgs, points)]
    view = {"table": table, "center": [round(center[0] / width, 5), round(center[1] / height, 5)], "tracked": tracked}

    same = [i for i in images if i.shape == image.shape and np.mean(cv2.absdiff(i[::8, ::8], image[::8, ::8])) < 12]
    steady = np.median(np.stack(same), axis=0).astype(np.uint8) if len(same) > 1 else image
    lab = cv2.cvtColor(steady, cv2.COLOR_BGR2LAB).astype(np.float32)
    lab[..., 1:] *= 1.5  # O leite contra o plástico âmbar muda mais de cor que de brilho.
    length = points[-1, 1] - points[0, 1]
    top, bottom = points[0, 1] - .025 * length, points[-1, 1] + .025 * length
    if top < 0 or bottom > height - 1:
        top, bottom = max(0, top), min(height - 1, bottom)
    rows = np.arange(top, bottom, 1.0)
    window = max(5, round(.022 * length))
    if len(rows) < 6 * window:
        return gap("frasco_pequeno", **view)

    best = None
    for tilt in TILTS:
        bands = _bands(lab, center, tilt, rows, .045 * length)
        strength = _edges(bands, window)
        # O mesmo nível visto em ângulo certo dá a borda mais nítida.
        # Na dúvida vale a linha reta: inclinar só quando a melhora é clara.
        score = np.sort(strength)[-3:].mean() * (1 - .02 * abs(math.degrees(tilt)))
        if best is None or score > best[0]:
            best = score, tilt, strength, bands
    _, tilt, strength, bands = best
    peak = strength.max()
    if peak < 9:
        return gap("sem_borda", **view)
    candidates = []
    for row in range(window, len(rows) - window):
        near = strength[max(0, row - window):row + window + 1]
        if strength[row] == near.max() and strength[row] >= max(8, .3 * peak):
            above, below = (bands[a:b, :, 0].mean() for a, b in ((row - window, row), (row, row + window)))
            if below > .7 * above:  # Leite não é bem mais escuro que o que está em cima dele.
                candidates.append(row)
    if not candidates:
        return gap("sem_borda", **view)

    liquid = np.median(bands[max(candidates[-1] + window // 2, 0):], axis=(0, 1))
    brightness, tint = liquid[0], np.hypot(*(liquid[1:] / 1.5 - 128))

    def kilos(row):
        """Segue a linha do líquido até a régua e interpola entre os traços."""
        level = rows[row] - .5 + (points[:, 0] - center[0]) * math.tan(tilt)
        distance = points[:, 1] - level
        crossing = np.flatnonzero((distance[:-1] <= 0) & (distance[1:] > 0))
        if not len(crossing):
            return None
        i = crossing[0]
        part = -distance[i] / (distance[i + 1] - distance[i])
        return float(kgs[i] + part * (kgs[i + 1] - kgs[i]))

    chosen = candidates[-1]
    value = kilos(chosen)
    if value is None:
        return gap("fora_da_escala", **view)
    others = [round(v, 1) for row in candidates[:-1] if (v := kilos(row)) is not None]
    result = view | {"value": round(value, 1), "unit": "kg", "scale_max": float(kgs[0]), "tilt": round(float(math.tan(tilt)), 4),
                     "level": round(float((rows[chosen] - .5) / height), 5), "aspect": round(width / height, 5),
                     "others": others, "confidence": round(float(min(1, strength[chosen] / 30)), 2),
                     "weak": bool(strength[chosen] < 13)}  # Reflexo no frasco vazio chega perto disto.
    if brightness < 95 or tint > 45:
        return result | {"status": "lacuna", "reason": "nao_parece_leite"}
    return result | {"status": "provisorio", "reason": "borda_liquido_provisoria"}


# ---------- arquivos na pasta privada ----------

def _paths(data_dir, station):
    return data_dir / f"regua-{station}.json", data_dir / f"regua-{station}.jpg"


def save(data_dir, station, scale, jpeg):
    config, picture = _paths(data_dir, station)
    for path, data in ((picture, jpeg), (config, json.dumps(scale.as_dict()).encode())):
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(data)
        temporary.chmod(0o600)
        temporary.replace(path)


def load(data_dir, station):
    config, picture = _paths(data_dir, station)
    try:
        return Scale.parse(json.loads(config.read_text(encoding="utf-8")), decode(picture.read_bytes()))
    except (OSError, ValueError):
        return None
