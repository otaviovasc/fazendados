"""Uma foto a cada 3 segundos por webcam, sem gravar vídeo.

A webcam fica aberta e entrega um quadro por segundo, sem recompressão, só para
a tela e para a foto do instante da leitura. No disco entra um a cada três, e
apenas enquanto há uma ordenha aberta.
"""
import logging
import os
import selectors
import shutil
import subprocess
import threading
import time
from collections import deque
from uuid import uuid4

from .camera import physical_camera_lock, CameraError, stop_process
from .commissioning import inventory, saved_bindings
from .storage import Store, utc_now

INTERVAL = 3.0
STALL = 6.0
MIN_FREE_MIB = 1024
MAX_FRAME = 8 * 1024 * 1024
END = b"\xff\xd9"


def command(device, resolution="1920x1080"):
    if device == "sim":
        return ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-re", "-f", "lavfi",
                "-i", f"testsrc2=size={resolution}:rate=1", "-c:v", "mjpeg", "-q:v", "4",
                "-flush_packets", "1", "-f", "image2pipe", "pipe:1"]
    # Esta webcam só entrega 30 quadros por segundo. O filtro descarta o excesso antes de decodificar.
    drop = r"noise=drop='if(gte(pts*tb-ld(0)\,0.95)\,st(0\,pts*tb)*0\,1)',mjpeg2jpeg"
    return ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "v4l2", "-input_format", "mjpeg",
            "-video_size", resolution, "-i", device, "-map", "0:v:0", "-c:v", "copy", "-bsf:v", drop,
            "-flush_packets", "1", "-f", "image2pipe", "pipe:1"]


def split_frames(buffer):
    """Separa os JPEGs completos do começo do buffer e devolve o resto."""
    frames = []
    while (end := buffer.find(END)) >= 0:
        frame, buffer = bytes(buffer[:end + 2]), buffer[end + 2:]
        start = frame.find(b"\xff\xd8\xff")
        if start >= 0:
            frames.append(frame[start:])
    return frames, buffer


def write_photo(store, data, *, kind, station, cycle_id=None, at=None):
    """Grava o arquivo e o registro. Chame fora de uma transação."""
    at = at or utc_now()
    session = store.session()
    folder = store.data_dir / "fotos" / station / session["id"]
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / f"{at.replace(':', '-').replace('+00-00', 'Z')}-{kind}-{uuid4().hex[:6]}.jpg"
    path.write_bytes(data)
    path.chmod(0o600)
    with store.transaction():
        store.db.execute(
            "INSERT INTO photos(farm_id,session_id,cycle_id,station,kind,at,path) VALUES (?,?,?,?,?,?,?)",
            (store.farm_id, session["id"], cycle_id, station, kind, at, str(path.relative_to(store.data_dir))))
    return path


class CameraWorker(threading.Thread):
    def __init__(self, data_dir, station="T1", *, device=None, resolution="1920x1080", interval=INTERVAL):
        super().__init__(daemon=True, name=f"camera-{station}")
        self.data_dir, self.station = data_dir, station
        self.fixed_device, self.resolution, self.interval = device, resolution, interval
        self.stopping = threading.Event()
        self.aim_until = 0.0
        self.status = "parada"
        self.device_id = None
        self._latest = None
        self._recent = deque(maxlen=3)
        self._saved_at = 0.0

    def aim(self, seconds=180):
        """Liga a imagem para mirar a câmera, sem guardar fotos."""
        self.aim_until = time.monotonic() + seconds

    def latest(self, max_age=STALL):
        frame = self._latest
        return frame if frame and time.monotonic() - frame[1] <= max_age else None

    def recent(self, max_age=STALL):
        """Últimas fotos, da mais antiga para a mais nova, para o leitor descontar bolhas e reflexos."""
        return [frame for frame in list(self._recent) if time.monotonic() - frame[1] <= max_age]

    def view(self):
        frame = self._latest
        return {"status": self.status, "age": round(time.monotonic() - frame[1], 1) if frame else None,
                "stamp": frame[2] if frame else None}

    def _wanted(self):
        """(dispositivo, id, guardar?) — ou None quando não há por que abrir a câmera."""
        try:
            with Store(self.data_dir) as store:
                recording = store.milking()["phase"] == "active"
                if not recording and time.monotonic() > self.aim_until:
                    self.status = "parada"
                    return None
                if self.fixed_device:
                    return self.fixed_device, self.fixed_device, recording
                row = saved_bindings(store).get(self.station)
        except (ValueError, OSError):
            self.status = "parada"
            return None
        if not row:
            self.status = "sem_camera"
            return None
        if not any(entry["id"] == row["device_id"] for entry in inventory()):
            self.status = "desconectada"
            return None
        return row["device"], row["device_id"], recording

    def _save(self, data, at):
        if time.monotonic() - self._saved_at < self.interval - 0.3:
            return
        if shutil.disk_usage(self.data_dir).free < MIN_FREE_MIB * 1024 ** 2:
            self.status = "disco_cheio"
            return
        with Store(self.data_dir) as store:
            if store.milking()["phase"] != "active":
                return
            write_photo(store, data, kind="serie", station=self.station,
                        cycle_id=store.state(self.station).get("cycle_id"), at=at)
        self._saved_at = time.monotonic()

    def _stream(self, target):
        device, self.device_id, recording = target
        if self.status != "sem_sinal":  # Depois de uma falha, o aviso fica até chegar imagem.
            self.status = "ligando"
        buffer, last, checked = bytearray(), time.monotonic(), time.monotonic()
        with subprocess.Popen(command(device, self.resolution), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as process:
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while not self.stopping.is_set():
                        if selector.select(timeout=0.5):
                            block = os.read(process.stdout.fileno(), 1 << 20)
                            if not block:
                                break
                            frames, buffer = split_frames(buffer + block)
                            if len(buffer) > MAX_FRAME:
                                buffer = bytearray()
                            if frames:
                                last, at = time.monotonic(), utc_now()
                                self._latest, self.status = (frames[-1], last, at), "ativa"
                                self._recent.append(self._latest)
                                if recording:
                                    self._save(frames[-1], at)
                        now = time.monotonic()
                        if now - last > STALL:
                            self.status, self._latest = "sem_sinal", None
                            break
                        if now - checked >= 1:
                            checked, current = now, self._wanted()
                            if current is None or current[:2] != target[:2]:
                                self._latest = None
                                return
                            recording = current[2]
            finally:
                stop_process(process)
        if not self.stopping.is_set():
            self.status, self._latest = "sem_sinal", None

    def run(self):
        while not self.stopping.is_set():
            try:
                target = self._wanted()
                if target:
                    with physical_camera_lock(self.data_dir, target[0], self.station):
                        self._stream(target)
            except (CameraError, OSError, ValueError) as error:
                self.status = "sem_sinal"
                logging.warning("Câmera %s: %s", self.station, type(error).__name__)
            except Exception:  # Uma falha da câmera nunca derruba a tela da ordenha.
                self.status = "sem_sinal"
                logging.exception("Câmera %s", self.station)
            self.stopping.wait(1)

    def stop(self):
        self.stopping.set()
        self.join(timeout=8)
