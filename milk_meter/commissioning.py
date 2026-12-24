"""Vínculo entre uma webcam do notebook e um medidor físico."""
from contextlib import ExitStack
import fcntl
from hashlib import sha256
from pathlib import Path

STATIONS = ("T1", "T2", "T3")


def inventory(demo=False, by_path=Path("/dev/v4l/by-path"), sys_video=Path("/sys/class/video4linux")):
    if demo:
        return [{
            "id": f"demo-{index}", "label": f"Webcam simulada {index:02}", "device": None, "simulated": True,
        } for index in range(1, 4)]
    cameras = []
    seen = set()
    for link in sorted(by_path.glob("*-video-index0")):
        try:
            target = link.resolve(strict=True)
            if not link.is_symlink() or not target.is_char_device() or not target.name.startswith("video"):
                continue
            number = target.stat().st_rdev
            if number in seen:
                continue
            seen.add(number)
            video = sys_video / target.name
            name = (video / "name").read_text().strip()
            hardware = (video / "device").resolve()
            usb = next((node for node in (hardware, *hardware.parents) if (node / "idVendor").is_file()), None)
            signature = [name, link.name]
            if usb is not None:
                for item in ("idVendor", "idProduct", "serial"):
                    path = usb / item
                    if path.is_file():
                        signature.append(path.read_text().strip())
            token = sha256("\0".join(signature).encode()).hexdigest()[:24]
            port = link.name.split("-usb-", 1)[-1].removesuffix("-video-index0")
            cameras.append({"id": token, "label": f"{name} · {port}", "device": str(link), "simulated": False})
        except OSError:
            continue  # A câmera pode ter sido desconectada durante a leitura.
    return cameras


def saved_bindings(store, demo=False):
    return {row["station"]: dict(row) for row in store.db.execute(
        """SELECT station,device_id,label,device FROM camera_bindings
           WHERE farm_id=? AND simulated=?""", (store.farm_id, int(demo))
    )}


def setup_snapshot(store, demo):
    devices = inventory(demo)
    identifiers = {device["id"] for device in devices}
    bindings = saved_bindings(store, demo)
    return {
        "devices": [{key: row[key] for key in ("id", "label", "simulated")} for row in devices],
        "bindings": {
            station: {"device_id": row["device_id"], "label": row["label"], "connected": row["device_id"] in identifiers}
            for station, row in bindings.items()
        },
    }


def configure(store, bindings, *, demo, at, during_milking=False):
    if not isinstance(bindings, dict) or set(bindings) != set(STATIONS):
        raise ValueError("Informe o vínculo dos três medidores, deixando os demais em branco.")
    requested = [value for value in bindings.values() if value is not None]
    if any(not isinstance(value, str) for value in requested) or len(set(requested)) != len(requested):
        raise ValueError("Cada webcam pode ser usada em apenas um medidor.")
    devices = {row["id"]: row for row in inventory(demo)}
    previous = saved_bindings(store, demo)
    edited = {station: value for station, value in bindings.items()
              if value != previous.get(station, {}).get("device_id")}
    if not edited:
        return {"ok": True}
    if store.milking()["phase"] == "active" and not during_milking or store.any_active():
        raise ValueError("A configuração pode ser ajustada antes da próxima ordenha.")
    if any(value is not None and value not in devices for value in edited.values()):
        raise ValueError("Selecione uma webcam que esteja conectada neste notebook.")
    with ExitStack() as locks:
        if not demo:
            for station in edited:
                handle = locks.enter_context((store.data_dir / f"{station.lower()}.lock").open("a"))
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ValueError(f"Pare o coletor de {station} antes de trocar a webcam.") from None
        for station in edited:
            store.db.execute("DELETE FROM camera_bindings WHERE farm_id=? AND simulated=? AND station=?",
                             (store.farm_id, int(demo), station))
        for station, key in edited.items():
            if key is not None:
                row = devices[key]
                store.db.execute("INSERT INTO camera_bindings VALUES (?,?,?,?,?,?,?)",
                                 (store.farm_id, int(demo), station, key, row["device"], row["label"], at))
        store.event("cameras_configuradas", at, {"postos": list(edited), "simulacao": demo})
    return {"ok": True}


def assigned_device(store):
    row = saved_bindings(store).get(store.station)
    if not row:
        raise ValueError(f"Vincule uma webcam ao medidor {store.station} na etapa Câmeras.")
    return row["device"], row["device_id"]
