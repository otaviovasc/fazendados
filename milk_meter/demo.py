"""Ensaio interativo, separado da Fazenda e de qualquer webcam real."""
from contextlib import ExitStack
from datetime import datetime, timedelta
import json
from threading import Event, Thread
from time import monotonic
from zoneinfo import ZoneInfo

from .camera import HEIGHT, WIDTH, write_preview
from .commissioning import STATIONS, inventory, saved_bindings
from .detector import Detector
from .fixture import catalog
from .storage import Store, private_directory, utc_now

FARM_ID = "fazenda-demonstracao-operador"
TIMEZONE = "America/Sao_Paulo"

# A demonstração é deliberadamente determinística.  Estes valores nunca são
# usados pelo coletor de campo: servem apenas para a tela poder ser exercitada
# sem câmera, rede ou banco remoto.
DEMO_OFFSETS = (0.0, 1.7, 3.4)
DEMO_PERIODS = (8.0, 9.2, 10.4)
DEMO_TARGETS = (11.6, 9.8, 14.3)
DEMO_ANIMALS = ("a-demo-01", None, "a-demo-02")


def demo_waveform(station, elapsed_seconds):
    """Retorna o próximo estado sintético de uma teteira.

    A função não toca em armazenamento e é a única fonte das ondas do modo
    demo.  Mantê-la pura deixa o replay testável e evita que uma execução de
    demonstração possa fabricar dados no modo de produção.
    """
    if station not in STATIONS:
        raise ValueError("Posto de demonstração inválido.")
    index = STATIONS.index(station)
    local = elapsed_seconds - DEMO_OFFSETS[index]
    if local < 0:
        return {
            "level": 0.01, "reading": None, "reason": None, "foam": False,
            "camera_failure": False, "slot": -1, "animal_id": None,
        }
    period = DEMO_PERIODS[index]
    slot = int(local // period)
    phase = local % period
    # Entrada, platô, drenagem e três amostras vazias para fechamento.
    if phase < 0.8:
        level = 0.01
    elif phase < 1.6:
        level = 0.30 + (phase - 0.8) * 0.55
    elif phase < 5.7:
        level = 0.74
    elif phase < 6.5:
        level = max(0.01, 0.74 - (phase - 5.7) * 0.90)
    else:
        level = 0.01
    # Uma lacuna visual sem alterar o relógio do ciclo. O ciclo continua, mas
    # fica marcado para revisão e a imagem ausente é detectável depois.
    camera_failure = station == "T3" and slot % 4 == 2 and 2.8 <= phase < 3.6
    foam = station == "T2" and slot % 3 == 1 and 3.25 <= phase < 3.85
    target = DEMO_TARGETS[index] + 0.3 * (slot % 3)
    reading = {
        "status": "provisorio", "unit": "L", "scale_max": 42,
        "value": round(target * min(1.0, level / 0.74), 1),
    } if level > 0.15 and not camera_failure else None
    return {
        "level": None if camera_failure else level,
        "reading": reading,
        "reason": "camera_indisponivel" if camera_failure else "espuma_alta" if foam else None,
        "foam": foam,
        "camera_failure": camera_failure,
        "slot": slot,
        "animal_id": DEMO_ANIMALS[index] if slot % 2 == 0 else None,
    }


def prepare(data_dir, farm_id=None, snapshot=None):
    exported = None
    if snapshot:
        with private_directory(snapshot).open(encoding="utf-8") as source:
            exported = json.load(source)
        snapshot_id = (exported.get("state") or exported)["farm"]["id"]
        if farm_id and snapshot_id != farm_id:
            raise ValueError("O export pertence a outra Fazenda.")
        farm_id = snapshot_id
    synthetic = farm_id is None or farm_id == FARM_ID
    with Store(data_dir, farm_id or FARM_ID) as store:
        existing = store.session()
        if existing and existing["mode"] != "demo":
            raise ValueError("Use uma pasta separada para a demonstração.")
        if exported:
            store.import_snapshot(exported)
        if not existing:
            store.ensure_session(TIMEZONE, utc_now(), mode="demo")
            store.action("camera_bindings", {"bindings": dict(zip(STATIONS, [device["id"] for device in inventory(True)]))})
        if existing or not synthetic:
            return
        fixture = catalog(store.farm_id)
        state = fixture["state"]
        today = datetime.now(ZoneInfo(TIMEZONE)).date()
        state["sessions"] = []
        state["groups"][0]["name"] = "Lote 2 · uma ordenha"
        state["groups"][1]["name"] = "Lote 1 · duas ordenhas"
        from pathlib import Path
        geometry = json.loads(Path(__file__).with_name("demo-map.json").read_text(encoding="utf-8"))
        state["farmBoundary"] = {"polygon": geometry["boundary"]}
        aliases = {"Pasto 5": "p-demo-1", "Pasto 3": "p-demo-2"}
        state["pastures"] = [
            {"farmId": store.farm_id, "id": aliases.get(pasture["name"], f"demo-pasto-{index}"), **pasture}
            for index, pasture in enumerate(geometry["pastures"], 1)
        ]
        start, joined = (today - timedelta(days=days) for days in (12, 8))
        state["occupancies"][0]["start"] = start.isoformat()
        state["assignments"][0]["start"] = joined.isoformat()
        state["occupancies"].append({"id": "ocupacao-demo-2", "groupId": "lote-demo", "pastureId": "p-demo-2",
                                     "start": start.isoformat(), "end": None})
        state["assignments"].append({"id": "lotacao-demo-2", "animalId": "a-demo-02", "groupId": "lote-demo",
                                     "start": joined.isoformat(), "end": None})
        store.import_snapshot(fixture)
        store.action("session_context", {"plan": "ambos", "shift": "manha",
                                         "first_group_id": "lote-demo-1", "second_group_id": "lote-demo"})


def preview(data_dir, station, level):
    """Quadro geométrico de demonstração sem usar uma webcam do computador."""
    pixels = bytearray([42]) * (WIDTH * HEIGHT)
    top, bottom, left, right = 12, 110, 60, 100
    water = bottom - int((bottom - top) * level)
    for y in range(top, bottom):
        color = 122 if y >= water else 213
        start = y * WIDTH + left
        pixels[start:start + right - left] = bytes([color]) * (right - left)
        if y % 6 == 0:
            pixels[start:start + 7] = bytes([64]) * 7
    filename = "preview.png" if station == "T1" else f"preview-{station}.png"
    write_preview(data_dir / filename, bytes(pixels))


def run_workers(data_dir, stop):
    data_dir = private_directory(data_dir)
    with ExitStack() as stack:
        stations = [stack.enter_context(Store(data_dir, station=station)) for station in STATIONS]
        detectors = [Detector(store) for store in stations]
        started = monotonic()
        active_session = None
        preview_tick = {station: -1 for station in STATIONS}
        for station in STATIONS:
            preview(data_dir, station, 0.27)
        try:
            while not stop.wait(0.2):
                primary = stations[0]
                session = primary.session()
                if not session or primary.milking()["phase"] != "active":
                    active_session = None
                    continue
                if session["id"] != active_session:
                    active_session = session["id"]
                    started = monotonic()
                    for detector in detectors:
                        detector.recover(utc_now())
                cameras = saved_bindings(primary, demo=True)
                elapsed_seconds = monotonic() - started
                for index, detector in enumerate(detectors):
                    station = STATIONS[index]
                    if station not in cameras:
                        continue
                    scenario = demo_waveform(station, elapsed_seconds)
                    evidence = {
                        "fonte": "demo_interativa",
                        "sinal": "espuma" if scenario["foam"] else "camera_sem_imagem"
                        if scenario["camera_failure"] else "sintetico",
                    }
                    if scenario["foam"]:
                        # ``sample`` aceita lacuna de imagem; espuma é uma
                        # lacuna de qualidade com sinal presente e precisa ser
                        # anexada explicitamente ao ciclo em andamento.
                        detector.gap(utc_now(), "espuma_alta", evidence=evidence)
                    detector.sample(
                        utc_now(), scenario["level"],
                        reading=scenario["reading"],
                        reason=scenario["reason"], evidence=evidence,
                    )
                    value = (scenario["reading"] or {}).get("value", 0)
                    second = int(elapsed_seconds)
                    if second != preview_tick[station]:
                        preview(data_dir, station, value / 42)
                        preview_tick[station] = second
        finally:
            for detector in detectors:
                detector.finish(utc_now())


def serve_demo(data_dir, port, photo_demo=None, *, farm_id=None, snapshot=None, catalog_url=None):
    from .interface import serve
    if catalog_url and not farm_id and not snapshot:
        raise ValueError("Informe a Fazenda do catálogo conectado.")
    prepare(data_dir, farm_id, snapshot)
    stop = Event()
    worker = Thread(target=run_workers, args=(data_dir, stop))
    worker.start()
    try:
        serve(data_dir, port, photo_demo=photo_demo, catalog_url=catalog_url)
    finally:
        stop.set()
        worker.join()
