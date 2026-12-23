import csv, sys, cv2, pathlib, os
os.umask(0o077)
if len(sys.argv)!=8: sys.exit('Uso: python3 marcar.py video.mkv segundos ciclo posto anotador calibracao artefato')
_,src,t,ciclo,posto,autor,cal,arte=sys.argv
path=pathlib.Path(src).resolve()
cam=cv2.VideoCapture(str(path))
cam.set(cv2.CAP_PROP_POS_MSEC,float(t)*1000)
ok,img=cam.read()
cam.release()
if not ok: sys.exit('Quadro indisponível')
points=[]
def click(e,x,y,*_):
    if e==cv2.EVENT_LBUTTONDOWN and len(points)<2: points.append((x,y))
cv2.namedWindow('Bordas',cv2.WINDOW_NORMAL)
cv2.setMouseCallback('Bordas',click)
print('Vídeo vertical. Clique topo da espuma e depois limite do líquido na mesma coluna. S salva, R limpa, I ilegível, Q sai.')
while True:
    frame=img.copy()
    for x,y in points: cv2.circle(frame,(x,y),4,(0,255,0),-1)
    cv2.imshow('Bordas',frame)
    k=cv2.waitKey(40)&255
    if k==ord('q'): break
    if k==ord('r'): points.clear()
    if k not in (ord('s'),ord('i')): continue
    vals=['','','','ilegivel']
    if k==ord('s'):
        if len(points)!=2 or points[0][1]>points[1][1] or abs(points[0][0]-points[1][0])>12:
            print('Revise os dois pontos. R limpa.'); continue
        vals=[points[0][0],points[0][1],points[1][1],'visivel']
    dest=path.parent/'rotulos.csv'
    with dest.open('a') as f:
        if not f.tell(): f.write(pathlib.Path(__file__).with_name('rotulos.csv').read_text())
        csv.writer(f).writerow([path.parent.name,ciclo,posto,path.name,t,*vals,arte,autor,cal])
    points.clear()
    print('Salvo',vals)
cv2.destroyAllWindows()
