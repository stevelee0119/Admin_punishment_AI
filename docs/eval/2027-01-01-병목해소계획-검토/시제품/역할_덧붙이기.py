# 장소 고르기 시제품: '…에서'마다 번호를 붙이고 AI는 역할만 고른다
import argparse,collections,json,re,statistics,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent; R=Path(sys.argv.pop(1)).resolve(); sys.path.insert(0,str(R/'backend'))
from app.dialogue import engine_read as ER, where as W, morph as M
SYSTEM=(HERE/sys.argv.pop(1)).read_text(encoding='utf-8')
def choose(raw,text):
    role=str((raw or {}).get('역할') or '').strip()
    took,pl=W.choose(raw,text)
    return (True,None) if took and pl and role in('떠난 곳','장소 아님') else (took,pl)
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--cases'); ap.add_argument('--raw'); ap.add_argument('--base'); ap.add_argument('--shard',default='0/1'); a=ap.parse_args()
    d=json.load(open(a.cases,encoding='utf-8')); sealed=d.get('split')=='holdout'; cases=d.get('cases') or d['place']
    i,n=map(int,a.shard.split('/')); cases=cases[i::n]
    raws=json.load(open(a.raw,encoding='utf-8')) if Path(a.raw).exists() else {}
    llm=None; sq=lambda s:None if s is None else re.sub(r'\s','',s)
    base=json.load(open(a.base)) if a.base and Path(a.base).exists() else {}
    T=collections.defaultdict(collections.Counter); times=[]
    for c in cases:
        x=c['text']
        first={sq(c['place']),*(sq(y) for y in c.get('also') or [])}
        want={sq(c['full'])} if c.get('full') else first|({sq(c['left'])} if c.get('left') else set())
        if c['id'] not in raws:
            if llm is None:
                from app.inference.llm import LlamaAdapter; llm=LlamaAdapter(R/'models/ax4/model-manifest.json'); assert llm.status().available
            t0=time.perf_counter()
            try: r=llm.complete_json(SYSTEM,'문장: '+x+'\n답:',{'required':['장소']},120)
            except Exception as e: r=None
            raws[c['id']]={'raw':r,'secs':time.perf_counter()-t0}; Path(a.raw).write_text(json.dumps(raws,ensure_ascii=False,indent=0),encoding='utf-8')
        r=raws[c['id']]; times.append(r['secs']); took,pl=choose(r['raw'],x); got=pl if took else ER._loc(x); ok=sq(got) in want
        b=(base.get(c['id']) or {}).get('ai')
        for k in('합계',c['kind']): T[k]['n']+=1; T[k]['ok']+=ok; T[k]['base']+=bool(b); T[k]['+']+=ok and b is False; T[k]['-']+=(not ok) and b is True; T[k]['걸림']+=not took
        if not sealed and (not ok): print('X' if b else 'x',c['id'],c['kind'],x,r['raw'],'→',got,'| 정답',c['place'])
    for k,t in T.items(): print(k,dict(t))
    print('중앙값',round(statistics.median(times),2),'최대',round(max(times),1))
main()
