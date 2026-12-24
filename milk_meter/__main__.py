import argparse
import fcntl
import json
import os
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .adapters import ShadowWriter, simulate
from .detector import Detector, elapsed
from .fixture import CASES, catalog, samples
from .storage import Store, utc_now

TIMEZONE = "America/Sao_Paulo"

@contextmanager
def capture_lock(data_dir, station="T1"):
    with (data_dir / f"{station.lower()}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Já existe um coletor nesta pasta de dados.") from error
        yield

def replay(store, *, after_cycle=None):
    clock = datetime(2026, 1, 15, 8, tzinfo=timezone.utc)
    store.ensure_session(TIMEZONE, clock.isoformat(), mode="replay", group_id="lote-demo", new=True)
    detector = Detector(store)
    for index, case in enumerate((*CASES, "sentinela"), 1):
        for sample_index, level in enumerate(samples(case)):
            if case == "reinicio" and sample_index == 9:
                # O processo cai após a abertura e retorna antes da drenagem.
                detector = Detector(store)
                detector.recover(clock.isoformat())
            at = clock.isoformat()
            if level is None:
                detector.sample(at, None, reason="camera_desconectada")
            else:
                detector.sample(at, level, evidence={"fonte": "fixture_sintetica"})
            clock += timedelta(milliseconds=200)
        if after_cycle:
            after_cycle(index, case)
    detector.finish(clock.isoformat())
    snapshot = store.snapshot()
    cycles = snapshot["cycles"]
    pending = sum(cycle["state"] == "revisar" for cycle in cycles)
    missing = sum(cycle["reading"] is None for cycle in cycles)
    return {
        "ciclos_do_aceite": len(cycles) - 1,
        "decimo_primeiro_capturado": len(cycles) == len(CASES) + 1,
        "total_salvo_local": len(cycles),
        "identificados_automaticamente": sum(cycle["animal_id"] is not None for cycle in cycles),
        "sem_leitura_automatica": missing,
        "pendentes": pending,
        "lacunas_detectadas": sum(gap["kind"] == "lacuna_aberta" for gap in snapshot["gaps"]),
        "maior_latencia_salvamento_ms": round(1000 * max(elapsed(c["ended_at"], c["saved_at"]) for c in cycles)),
        "atividade": snapshot["metrics"],
        "envios_reais": 0,
    }

def parse():
    parser = argparse.ArgumentParser(description="MilkMeter offline para até três webcams.")
    parser.add_argument("--dados", type=Path, required=True, help="Pasta privada fora do Git.")
    commands = parser.add_subparsers(dest="command", required=True)
    replayer = commands.add_parser("replay", help="Roda 10 casos sintéticos e um ciclo sentinela.")
    replayer.add_argument("--sem-cadastro", action="store_true")
    reader = commands.add_parser("importar", help="Importa apenas os campos mínimos de um snapshot autorizado.")
    reader.add_argument("--fazenda", required=True)
    reader.add_argument("--snapshot", type=Path, required=True)
    ui = commands.add_parser("painel", help="Serve apenas no loopback.")
    ui.add_argument("--porta", type=int, default=8781)
    ui.add_argument("--foto-demo", type=Path)
    ui.add_argument("--calibracao-demo", type=Path)
    ui.add_argument("--sync-config", type=Path)
    ui.add_argument("--fazendados-url")
    ui.add_argument("--sincronizar-medicoes", action="store_true")
    daily = commands.add_parser("operar", help="Tela diária do ordenhador, com câmera e cadastro.")
    daily.add_argument("--porta", type=int, default=8790)
    daily.add_argument("--fazendados-url", default="https://fazendados-production.up.railway.app")
    daily.add_argument("--janela", action="store_true", help="Abre em tela cheia e encerra ao fechar a janela.")
    daily.add_argument("--dispositivo", choices=("sim",), help="Câmera simulada, para ensaio.")
    demo = commands.add_parser("demo", help="Simula três câmeras e a rotina do operador no painel.")
    demo.add_argument("--porta", type=int, default=8781)
    demo.add_argument("--foto-demo", type=Path)
    demo.add_argument("--fazenda")
    demo.add_argument("--snapshot", type=Path)
    demo.add_argument("--fazendados-url")
    estimated = commands.add_parser("estimar-litros", help="Estimativa sem efeito na sincronização.")
    estimated.add_argument("kg")
    validation = commands.add_parser("validar-conversao", help="Ativa perfil local após ensaio independente.")
    validation.add_argument("--posto", choices=("T1", "T2", "T3"), required=True)
    validation.add_argument("--densidade", required=True)
    validation.add_argument("--medidor", required=True)
    validation.add_argument("--pares", type=Path, required=True)
    prepare = commands.add_parser("preparar-posto", help="Cria a configuração local antes de vincular a webcam.")
    prepare.add_argument("--fazenda", required=True)
    prepare.add_argument("--fuso", default=TIMEZONE)
    lifecycle = commands.add_parser("ordenha", help="Controla a sessão sem navegador.")
    lifecycle.add_argument("acao", choices=("preparar", "iniciar", "encerrar", "rede-restaurada"))
    lifecycle.add_argument("--sync-config", type=Path)
    photo = commands.add_parser("ler-foto", help="Ensaio ótico local. Não grava uma medição.")
    photo.add_argument("foto", type=Path)
    photo.add_argument("--regua", type=Path, required=True)
    commands.add_parser("csv", help="Exporta a sessão atual para stdout. Redirecione para uma pasta privada.")
    commands.add_parser("simular-envio", help="Registra recibos falsos locais.")
    merge = commands.add_parser("unir", help="Revisão posterior de dois segmentos provisórios vizinhos.")
    merge.add_argument("ciclo")
    merge.add_argument("vizinho")
    split = commands.add_parser("dividir", help="Revisão posterior de um limite apontado no vídeo.")
    split.add_argument("ciclo")
    split.add_argument("instante", help="Timestamp ISO, incluindo fuso.")
    camera = commands.add_parser("capturar", help="Abre uma câmera Linux. Nunca use com o coletor auxiliar simultâneo.")
    camera.add_argument("--fazenda")
    camera.add_argument("--dispositivo", help="Substituição explícita do vínculo salvo, para bancada.")
    camera.add_argument("--baseline", type=Path)
    camera.add_argument("--regua", type=Path)
    camera.add_argument("--posto", choices=("T1", "T2", "T3"), default="T1")
    camera.add_argument("--resolucao", default="1280x720")
    camera.add_argument("--fps", type=int, default=10)
    camera.add_argument("--reserva-mib", type=int, default=1024)
    camera.add_argument("--limite-video-mib", type=int, default=4096)
    camera.add_argument("--fuso", default=TIMEZONE)
    camera.add_argument("--lote")
    camera.add_argument("--turno", choices=("manha", "tarde", "unica"))
    camera.add_argument("--data-operacional")
    camera.add_argument("--nova-sessao", action="store_true")
    mode = commands.add_parser("modo", help="Marca lavagem ou pausa sem inferir ciclo.")
    mode.add_argument("modo", choices=("lavagem", "pausa", "captura"))
    return parser.parse_args()

def main():
    os.umask(0o077)
    args = parse()
    if args.command == "estimar-litros":
        from .conversion import estimate
        print(json.dumps({"litros_estimados": estimate(args.kg), "densidade_kg_l": 1.030, "validado": False}))
        return
    if args.command == "operar":
        from .operar import serve as operate
        operate(args.dados, args.porta, args.fazendados_url, window=args.janela, device=args.dispositivo)
        return
    if args.command == "demo":
        from .demo import serve_demo
        serve_demo(args.dados, args.porta, args.foto_demo, farm_id=args.fazenda,
                   snapshot=args.snapshot, catalog_url=args.fazendados_url)
        return
    if args.command == "painel":
        from .interface import serve
        serve(args.dados, args.porta, photo_demo=args.foto_demo, calibration_demo=args.calibracao_demo,
              sync_config=args.sync_config, catalog_url=args.fazendados_url, publish_catalog=args.sincronizar_medicoes)
        return
    if args.command == "ler-foto":
        from .gauge import load_calibration, read_photo
        print(json.dumps(read_photo(args.foto, load_calibration(args.regua)), ensure_ascii=False))
        return
    farm = "fazenda-sintetica-t1" if args.command == "replay" else getattr(args, "fazenda", None)
    with Store(args.dados, farm, station=getattr(args, "posto", "T1")) as store:
        if args.command == "validar-conversao":
            from .conversion import configure
            with args.pares.open(encoding="utf-8", newline="") as source:
                print(json.dumps(configure(store, source, args.densidade, args.medidor, utc_now()), ensure_ascii=False))
        elif args.command == "importar":
            with args.snapshot.open(encoding="utf-8") as stream:
                store.import_snapshot(json.load(stream))
        elif args.command == "replay":
            with capture_lock(store.data_dir):
                if not args.sem_cadastro:
                    store.import_snapshot(catalog(store.farm_id))
                elif store.cache():
                    raise ValueError("Use uma pasta nova para replay sem cadastro.")
                print(json.dumps(replay(store), ensure_ascii=False, indent=2))
        elif args.command == "capturar":
            from .camera import run
            from .commissioning import assigned_device, saved_bindings
            if (store.session() or {}).get("mode") == "demo":
                raise ValueError("Use outra pasta privada para conectar uma webcam real.")
            with capture_lock(store.data_dir, store.station):
                profile = store.data_dir / f"conversao-{store.station}.json"
                if args.dispositivo and profile.exists():
                    binding = saved_bindings(store).get(store.station)
                    if not binding or args.dispositivo != binding["device"]:
                        raise ValueError("Desative o perfil do posto antes de usar outra webcam.")
                    device, device_id = assigned_device(store)
                else:
                    device, device_id = (args.dispositivo, None) if args.dispositivo else assigned_device(store)
                store.ensure_session(args.fuso, utc_now(), mode="camera", group_id=args.lote, shift=args.turno,
                                     operational_date=args.data_operacional, new=args.nova_sessao)
                run(store, device, args.baseline, args.resolucao, args.fps, args.reserva_mib,
                    args.limite_video_mib, station=store.station, gauge=args.regua, device_id=device_id)
        elif args.command == "preparar-posto":
            store.ensure_session(args.fuso, utc_now(), mode="camera")
        elif args.command == "ordenha":
            from .interface import boundary
            kinds = {"preparar": "milking_prepare", "iniciar": "milking_start", "encerrar": "milking_end"}
            result = store.action(kinds[args.acao], {}) if args.acao in kinds else {"boundary": "reconectou"}
            if result.get("boundary"):
                boundary(store.data_dir, result["boundary"], args.sync_config)
            print(json.dumps(store.milking(), ensure_ascii=False))
        elif args.command == "csv":
            store.export(sys.stdout)
        elif args.command == "simular-envio":
            print(json.dumps(simulate(store, ShadowWriter(store.data_dir / "recibos-sombra.sqlite"))))
        elif args.command == "unir":
            store.action("merge", {"cycle_id": args.ciclo, "other_id": args.vizinho})
        elif args.command == "dividir":
            store.action("split", {"cycle_id": args.ciclo, "at": args.instante})
        elif args.command == "modo":
            if store.session() is None:
                raise ValueError("Inicie uma sessão local.")
            Detector(store).mode(utc_now(), args.modo)

if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError) as error:
        # Exceções do sistema podem carregar caminhos de arquivos privados.
        if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError):
            print(str(error), file=sys.stderr)
        else:
            print("Não foi possível concluir o comando local.", file=sys.stderr)
        sys.exit(1)
