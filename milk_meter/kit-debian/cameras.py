"""Teste de captura concorrente. Não salva imagens."""
import argparse
import concurrent.futures as cf
import glob
import os
import time
import cv2

def dispositivos():
    found = {}
    for pattern in ('/dev/v4l/by-path/*-video-index0', '/dev/video*'):
        for path in sorted(glob.glob(pattern)):
            real = os.path.realpath(path)
            found.setdefault(real, path)
        if found:
            break
    return list(found.values())

def capturar(dev, segundos):
    cam = cv2.VideoCapture(dev, cv2.CAP_V4L2)
    try:
        if not cam.isOpened():
            return f'{dev} indisponível', False
        cam.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        cam.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cam.set(cv2.CAP_PROP_FPS, 10)
        inicio = time.monotonic()
        n = 0
        tamanho = '?'
        while time.monotonic() - inicio < segundos:
            ok, im = cam.read()
            if not ok:
                return f'{dev} falhou após {n} quadros', False
            tamanho = f'{im.shape[1]}x{im.shape[0]}'
            n += 1
        fps = n / (time.monotonic() - inicio)
        return f'{dev} {tamanho} | {n} quadros | {fps:.1f} fps', n > 0
    finally:
        cam.release()

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('devices', nargs='*')
    p.add_argument('--segundos', type=int, default=20)
    args = p.parse_args()
    devs = args.devices or dispositivos()
    if not devs or args.segundos < 1:
        p.error('Confira as câmeras com v4l2-ctl --list-devices e a duração.')
    print('Testando', devs, flush=True)
    with cf.ThreadPoolExecutor(max_workers=len(devs)) as pool:
        jobs = [pool.submit(capturar, d, args.segundos) for d in devs]
        resultados = [j.result() for j in jobs]
    for msg, ok in resultados:
        print(msg)
    raise SystemExit(int(not all(ok for _, ok in resultados)))
