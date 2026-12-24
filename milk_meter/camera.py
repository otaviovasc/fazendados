"""Uma única entrada V4L2, vídeo original segmentado e amostragem a 5 Hz."""
import json
import math
import os
import selectors
import shutil
import signal
import struct
import subprocess
import time
import zlib
import fcntl
import threading
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from .detector import Detector
from .storage import utc_now
from .gauge import GaugeError, find_liquid_boundary, load_calibration
from .commissioning import inventory

WIDTH, HEIGHT = 160, 120
FRAME_SIZE = WIDTH * HEIGHT
SEGMENT_SECONDS = 30
STATIONS = ("T1", "T2", "T3")


class CameraError(ValueError):
    """A webcam não pode ser aberta agora."""


def validate_device(device):
    """Valida o dispositivo antes de abrir a câmera, sem tocar no hardware."""
    if device == "sim":
        return "sim"
    path = Path(device)
    if not str(path).startswith("/dev/"):
        raise ValueError("Selecione a câmera por /dev/v4l/by-path, sem caminho arbitrário.")
    # A by-path symlink may appear after boot or after USB replug. Do not
    # resolve it only once. Each retry checks the current link and FFmpeg opens
    # the stable by-path token itself.
    return str(path)


def device_available(device):
    return device == "sim" or Path(device).is_char_device() or Path(device).exists()


@contextmanager
def physical_camera_lock(data_dir, device, station="T1"):
    """Impede que dois postos ou auxiliares abram a mesma câmera."""
    token = "sim" if device == "sim" else validate_device(device)
    # Synthetic cameras represent separate virtual workers. Real by-path
    # tokens map to one physical lock even if two station labels differ.
    if device == "sim":
        token = f"sim-{station}"
    elif Path(token).exists():
        token = os.path.realpath(token)
    safe = token.replace("/", "_").replace(" ", "_")
    lock_path = Path(data_dir) / f"camera-{safe}.lock"
    lock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with lock_path.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise CameraError("Esta câmera já está em uso por outro posto.") from error
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)

def write_preview(output_path, pixels):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    rows = b"".join(b"\0" + pixels[y * WIDTH:(y + 1) * WIDTH] for y in range(HEIGHT))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 0, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b""))
    output_path = Path(output_path)
    output_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = output_path.with_name(f".{output_path.name}.tmp")
    try:
        tmp.write_bytes(png)
        tmp.replace(output_path)
    except OSError:
        # Preview é descartável. O registrador de vídeo permanece dono da captura.
        pass


def downsample_gray(pixels, width, height, target_width=WIDTH, target_height=HEIGHT):
    """Nearest-neighbor preview/resampling without retaining raw imagery."""
    if width == target_width and height == target_height:
        return pixels
    output = bytearray(target_width * target_height)
    for row in range(target_height):
        source_row = min(height - 1, row * height // target_height)
        for column in range(target_width):
            source_column = min(width - 1, column * width // target_width)
            output[row * target_width + column] = pixels[source_row * width + source_column]
    return bytes(output)

class EmptyBaseline:
    def __init__(self, path):
        self.config = None
        if path:
            try:
                config = json.loads(Path(path).read_text(encoding="utf-8"))
                x, y, w, h = config["roi"]
                empty, occupied = config["mean_empty"], config["mean_occupied"]
                if (config["validated"] is True and all(type(v) is int for v in (x, y, w, h))
                    and 0 <= x < x + w <= WIDTH and 0 <= y < y + h <= HEIGHT
                    and all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 255 for v in (empty, occupied))
                    and abs(occupied - empty) >= 10):
                    self.config = (x, y, w, h, empty, occupied)
            except (OSError, KeyError, ValueError, TypeError):
                pass

    def level(self, pixels):
        if not self.config:
            return None
        x, y, w, h, empty, occupied = self.config
        rows = (pixels[row * WIDTH + x:row * WIDTH + x + w] for row in range(y, y + h))
        mean = sum(map(sum, rows)) / (w * h)
        return max(0.0, min(1.0, (mean - empty) / (occupied - empty)))

def command(device, width, height, fps, sample_width=WIDTH, sample_height=HEIGHT):
    if device == "sim":
        source = ["-re", "-f", "lavfi", "-i", f"testsrc2=size={width}x{height}:rate={fps}"]
        codec = ["-c:v", "mjpeg", "-q:v", "5"]
    else:
        source = ["-f", "v4l2", "-input_format", "mjpeg", "-video_size", f"{width}x{height}",
                  "-framerate", str(fps), "-i", device]
        codec = ["-c:v", "copy"]
    return [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", *source,
        "-map", "0:v:0", "-an", *codec, "-f", "segment", "-segment_time", str(SEGMENT_SECONDS),
        "-reset_timestamps", "1", "-segment_list", "trechos.csv", "%06d.mkv",
        "-map", "0:v:0", "-an", "-vf", f"fps=5,scale={sample_width}:{sample_height},format=gray",
        "-threads", "1", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
    ]

def stop_process(process):
    if process.poll() is None:
        process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()

def stream_frames(store, detector, baseline, ffmpeg, run_dir, disk_reason, previews, stopping,
                  station="T1", preview_path=None, gauge=None, sample_width=WIDTH, sample_height=HEIGHT):
    with subprocess.Popen(ffmpeg, cwd=run_dir, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                frame_size = sample_width * sample_height
                pending = bytearray()
                index = 0
                preview = None
                last_frame = time.monotonic()
                next_disk_check = last_frame
                while not stopping():
                    if callable(getattr(store, "is_closed", None)) and store.is_closed():
                        return "sessao_fechada", index
                    now = time.monotonic()
                    if now >= next_disk_check:
                        failure = disk_reason()
                        if failure:
                            return failure, index
                        next_disk_check = now + 1
                    if not selector.select(timeout=0.25):
                        if now - last_frame > 3:
                            return "camera_sem_quadros", index
                        continue
                    block = os.read(process.stdout.fileno(), frame_size - len(pending))
                    if not block:
                        return "camera_indisponivel", index
                    pending.extend(block)
                    if len(pending) != frame_size:
                        continue
                    pixels = bytes(pending)
                    pending.clear()
                    last_frame = time.monotonic()
                    evidence = {"trechos": str(run_dir.relative_to(store.data_dir) / "trechos.csv"),
                                "pts_s": index / 5, "camera": station, "posto": station}
                    at = utc_now()
                    level = baseline.level(downsample_gray(pixels, sample_width, sample_height, WIDTH, HEIGHT))
                    reading = None
                    if gauge is not None:
                        try:
                            reading = find_liquid_boundary(pixels, sample_width, sample_height, gauge)
                        except GaugeError:
                            reading = {"status": "lacuna", "reason": "calibracao_incompativel", "unit": "kg"}
                        evidence["gauge"] = reading or {"status": "lacuna", "reason": "borda_nao_detectada"}
                    sample = {"evidence": evidence, "reason": "sem_calibracao" if level is None else None}
                    if reading is not None:
                        sample["reading"] = reading
                    detector.sample(at, level, **sample)
                    if index % 5 == 0 and (preview is None or preview.done()):
                        preview_pixels = downsample_gray(pixels, sample_width, sample_height, WIDTH, HEIGHT)
                        preview = previews.submit(write_preview, preview_path or store.data_dir, preview_pixels)
                    index += 1
                return None, index
        finally:
            stop_process(process)

def run(store, device, baseline=None, resolution="1280x720", fps=10, min_free_mib=1024,
        max_video_mib=4096, station="T1", gauge=None, device_id=None):
    width, height = (int(part) for part in resolution.lower().split("x", 1))
    if not (0 < width <= 4096 and 0 < height <= 4096 and 5 <= fps <= 60 and min_free_mib > 0 and max_video_mib > 0):
        raise ValueError("Resolução, FPS ou limites de disco inválidos.")
    if station not in STATIONS:
        raise ValueError("Posto desconhecido. Use T1, T2 ou T3.")
    device = validate_device(device)
    if not shutil.which("ffmpeg"):
        raise ValueError("FFmpeg indisponível no Linux.")
    detector = Detector(store)
    baseline = EmptyBaseline(baseline)
    gauge_calibration = None
    if gauge is not None:
        try:
            candidate = load_calibration(gauge)
            if candidate.status == "validada" and len(candidate.anchors) >= 6:
                gauge_calibration = candidate
        except (GaugeError, ValueError, TypeError):
            pass  # A configuração ótica nunca impede o registro temporal.
    sample_width, sample_height = (480, 640) if gauge_calibration is not None else (WIDTH, HEIGHT)
    video_dir = store.data_dir / "camera" / station
    video_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    preview_path = store.data_dir / "preview.png" if station == "T1" else store.data_dir / f"preview-{station}.png"
    stopping = False

    def stop(_signal, _frame):
        nonlocal stopping
        stopping = True

    def disk_reason():
        if shutil.disk_usage(video_dir).free < min_free_mib * 1024 ** 2:
            return "disco_baixo"
        if sum(path.stat().st_size for path in video_dir.glob("*/*.mkv")) >= max_video_mib * 1024 ** 2:
            return "limite_video"
        return None

    handlers = {}
    if threading.current_thread() is threading.main_thread():
        handlers = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
    delay = 1
    session = store.session()
    session_id = session["id"] if session else None
    try:
        with physical_camera_lock(store.data_dir, device, station):
            detector.recover(utc_now())
            with ThreadPoolExecutor(max_workers=1) as previews:
                while not stopping:
                    if callable(getattr(store, "is_closed", None)) and store.is_closed():
                        time.sleep(0.5)
                        current = store.session()
                        if current and current["id"] != session_id:
                            session_id = current["id"]
                            detector = Detector(store)
                            detector.recover(utc_now())
                        continue
                    available = device_available(device)
                    if device_id and available:
                        available = any(row["id"] == device_id and row["device"] == device for row in inventory())
                    if not available:
                        detector.gap(utc_now(), "camera_indisponivel")
                        time.sleep(min(30, delay))
                        delay = min(30, delay * 2)
                        continue
                    ffmpeg = command(device, width, height, fps, sample_width, sample_height)
                    frames, reason = 0, disk_reason()
                    if not reason:
                        run_dir = video_dir / str(uuid4())
                        run_dir.mkdir(mode=0o700)
                        reason, frames = stream_frames(store, detector, baseline, ffmpeg, run_dir, disk_reason,
                                                        previews, lambda: stopping, station, preview_path,
                                                        gauge_calibration, sample_width, sample_height)
                        if not frames and not any(run_dir.iterdir()):
                            run_dir.rmdir()
                    if reason and reason != "sessao_fechada":
                        detector.gap(utc_now(), reason)
                        delay = 1 if frames >= 25 else min(30, delay * 2)
                        deadline = time.monotonic() + delay
                        while not stopping and time.monotonic() < deadline:
                            time.sleep(0.25)
    finally:
        try:
            detector.finish(utc_now())
        finally:
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
