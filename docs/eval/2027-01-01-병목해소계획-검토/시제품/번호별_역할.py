# 장소 고르기 시제품: '…에서'마다 번호를 붙이고 AI는 역할만 고른다
import argparse,collections,json,re,statistics,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent; R=Path(sys.argv.pop(1)).resolve(); sys.path.insert(0,str(R/'backend'))
from app.dialogue import engine_read as ER, where as W, morph as M
SYSTEM=(HERE/'번호별_역할_지시문.txt').read_text(encoding='utf-8')
def spots(text):
    out=[]
    for m in re.finditer(r'(\S+?)에서(?!\S*\?)',text):
        at=M.place_start(text,m.end(1)); at=m.start(1) if at is None else min(at,m.start(1))
        out.append((at,m.start(1),m.end(1)))
    return out
def marked(text,sp):
    for n in range(len(sp),0,-1): text=text[:sp[n-1][1]]+f'<{n}>'+text[sp[n-1][1]:]
    return text
def choose(raw,text,sp):
    if not isinstance(raw,dict): return False,None
    role={n:str(raw.get(str(n)) or '').strip() for n in range(1,len(sp)+1)}
    if any(v not in('한 곳','떠난 곳','기타') for v in role.values()): return False,None
    here=[n for n,v in role.items() if v=='한 곳']
    if not here: return True,None
    at,w,end=sp[here[0]-1]; name=re.sub(r'\s+',' ',text[w:end])
    return W.choose({'장소':name,'때':raw.get('때')},text)
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--cases'); ap.add_argument('--raw'); ap.add_argument('--base'); ap.add_argument('--shard',default='0/1'); a=ap.parse_args()
    d=json.load(open(a.cases,encoding='utf-8')); sealed=d.get('split')=='holdout'; cases=d.get('cases') or d['place']
    i,n=map(int,a.shard.split('/')); cases=cases[i::n]
    raws=json.load(open(a.raw,encoding='utf-8')) if Path(a.raw).exists() else {}
    llm=None; sq=lambda s:None if s is None else re.sub(r'\s','',s)
    base=json.load(open(a.base)) if a.base and Path(a.base).exists() else {}
    T=collections.defaultdict(collections.Counter); times=[]
    for c in cases:
        x=c['text']; sp=spots(x)
        first={sq(c['place']),*(sq(y) for y in c.get('also') or [])}
        want={sq(c['full'])} if c.get('full') else first|({sq(c['left'])} if c.get('left') else set())
        if c['id'] not in raws:
            if llm is None:
                from app.inference.llm import LlamaAdapter; llm=LlamaAdapter(R/'models/ax4/model-manifest.json'); assert llm.status().available
            t0=time.perf_counter()
            try: r=llm.complete_json(SYSTEM,'문장: '+marked(x,sp)+'\n답:',{'required':['1']},80) if sp else {}
            except Exception as e: r=None
            raws[c['id']]={'raw':r,'secs':time.perf_counter()-t0}; Path(a.raw).write_text(json.dumps(raws,ensure_ascii=False,indent=0),encoding='utf-8')
        r=raws[c['id']]; times.append(r['secs']); took,pl=choose(r['raw'],x,sp); got=pl if took else ER._loc(x); ok=sq(got) in want
        b=(base.get(c['id']) or {}).get('ai')
        for k in('합계',c['kind']): T[k]['n']+=1; T[k]['ok']+=ok; T[k]['base']+=bool(b); T[k]['+']+=ok and b is False; T[k]['-']+=(not ok) and b is True; T[k]['걸림']+=not took
        if not sealed and (not ok): print('X' if b else 'x',c['id'],c['kind'],marked(x,sp),r['raw'],'→',got,'| 정답',c['place'])
    for k,t in T.items(): print(k,dict(t))
    print('중앙값',round(statistics.median(times),2),'최대',round(max(times),1))
main()
