import csv,sys,statistics as st,math
rows=list(csv.DictReader(open(sys.argv[1],encoding='utf-8-sig')))
if not rows: sys.exit('Preencha uma linha por ciclo real, inclusive perdidos')
def num(x):
    n=float(x.replace(',','.'))
    if not math.isfinite(n): raise ValueError(x)
    return n
for posto in ['TODOS']+sorted(set(i['posto'] for i in rows)):
    a=[r for r in rows if posto=='TODOS' or r['posto']==posto]
    ref=[r for r in a if r['referencia'].strip()]
    errors=[(num(r['previsao'])-num(r['referencia']))/num(r['divisao']) for r in ref if r['previsao'].strip()]
    print(posto,'ciclos',len(a),'referências',len(ref),'pares',len(errors))
    if errors:
        e=sorted(map(abs,errors))
        print('MAE, P95, viés em divisões:',*[round(x,3) for x in (st.mean(e),e[math.ceil(.95*len(e))-1],st.mean(errors))])
    for key in ['autonomo_correto','acoes_operador','seg_operador','seg_revisao','erro_id','duplicata']:
        print(key,round(sum(num(r[key]) for r in a)/len(a)*100,2) if all(r[key].strip() for r in a) else 'incompleto','por 100 ciclos')
