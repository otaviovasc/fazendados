"""Um processo por posto. Vídeo contínuo segmentado, sem áudio, e eventos locais."""
import csv, datetime as dt, json, os, pathlib, re, select, shutil, subprocess, sys, time, uuid
os.umask(0o077)
if len(sys.argv)!=3 or sys.argv[1] not in ['T1','T2','T3']:
    sys.exit('Uso: python3 coletar.py T1 /dev/video2   (ou sim)')
posto,dev=sys.argv[1:]
sim=dev=='sim'
now=lambda:dt.datetime.now(dt.timezone.utc).isoformat()
out=pathlib.Path.home()/'milk-campo'/('sim' if sim else 'real')/(posto+'-'+uuid.uuid4().hex)
out.mkdir(parents=True)
if shutil.disk_usage(out).free<2e9 and not sim: sys.exit('Menos de 2 GB disponíveis')
inp=['-re','-f','lavfi','-i','testsrc2=size=640x360:rate=10','-c:v','mjpeg','-threads','1'] if sim else ['-f','v4l2','-input_format','mjpeg','-video_size',os.getenv('RES','1280x720'),'-framerate',os.getenv('FPS','10'),'-i',dev,'-c:v','copy']
cmd=['ffmpeg','-nostdin','-loglevel','warning',*inp,'-an','-f','segment','-segment_time','30','-reset_timestamps','1','-segment_list','trechos.csv','%06d.mkv']
start=time.monotonic()
(out/'meta.json').write_text(json.dumps(dict(posto=posto,utc=now(),cmd=cmd,sim=sim)))
print(out,flush=True)
p=subprocess.Popen(cmd,cwd=out,stderr=(out/'ffmpeg.log').open('w'))
with (out/'eventos.csv').open('w') as f:
    w=csv.writer(f)
    w.writerow(['utc','seg_aprox','ciclo','evento','dado'])
    ciclo=''
    def event(k,v=''):
        w.writerow([now(),round(time.monotonic()-start,3),ciclo,k,v])
        f.flush()
        os.fsync(f.fileno())
    event('abriu')
    print('i E2 A017 (lado/posição e código) | l 12,4 kg | l ? | d drenou | n nota | q sair',flush=True)
    try:
        while True:
            if p.poll()!=None: sys.exit('FFmpeg parou. Consulte ffmpeg.log')
            if shutil.disk_usage(out).free<1e9 and not sim: sys.exit('Disco baixo')
            if not select.select([sys.stdin],[],[],1)[0]: continue
            line=sys.stdin.readline()
            if not line or line.strip()=='q': break
            k,_,v=line.strip().partition(' ')
            if k=='i' and not ciclo and re.fullmatch('[ED][123] [A-Za-z0-9_-]+',v):
                ciclo=uuid.uuid4().hex
            elif k=='l' and ciclo and (v=='?' or re.fullmatch(r'[0-9]+([.,][0-9]+)? (kg|L|lb)',v)): pass
            elif k=='d' and ciclo: pass
            elif k=='n' and v: pass
            else:
                print('Comando inválido ou ciclo anterior aberto'); continue
            event(k,v)
            if k=='d': ciclo=''
            print('OK',k,v,flush=True)
    except KeyboardInterrupt: pass
    finally:
        if p.poll() is None:
            p.terminate()
            try: p.wait(8)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
        event('fechou_incompleto' if ciclo else 'fechou')
if not list(out.glob('*.mkv')): sys.exit('Sem vídeo válido. Verifique ffmpeg.log')
