import sys, json, time, statistics, os
import llama_cpp
from llama_cpp import Llama
p=sys.argv[1]; nctx=int(sys.argv[2]) if len(sys.argv)>2 else 2048; runs=int(sys.argv[3]) if len(sys.argv)>3 else 3
R="/home/user/admin_punishment_ai"
arts=json.load(open(f"{R}/packages/content/dev-package/articles.json"))
stat=next(a["text"] for a in arts if a["doc_id"]=="LAW_MPA" and a["article_locator"]=="제59조의2")
def hwm():
    for l in open("/proc/self/status"):
        if l.startswith(("VmHWM","VmRSS")): yield l.split()[0]+l.split()[1]
t=time.time(); llm=Llama(model_path=p, n_ctx=nctx, n_threads=4, n_gpu_layers=0, verbose=bool(os.environ.get("V")))
load=time.time()-t
rss_load=list(hwm())
pe,ge,outs=[],[],[]
for i in range(runs):
    llm.reset(); ctx=llm._ctx.ctx; llama_cpp.llama_perf_context_reset(ctx)
    o=llm.create_chat_completion(messages=[{"role":"system","content":"당신은 법령 조문을 정리하는 도우미입니다. 한국어로 답합니다."},
        {"role":"user","content":"다음 조문의 요지를 세 문장으로 정리하세요.\n\n"+stat}],temperature=0,max_tokens=128)
    pf=llama_cpp.llama_perf_context(ctx)
    pe.append(pf.n_p_eval/(pf.t_p_eval_ms/1000)); ge.append(pf.n_eval/(pf.t_eval_ms/1000))
    outs.append((pf.n_p_eval,pf.n_eval))
print(json.dumps({"model":p.split("/")[-1],"n_ctx":nctx,"size_bytes":os.path.getsize(p),"load_s":round(load,2),"rss_after_load":rss_load,
 "prompt_tok_s_median":round(statistics.median(pe),1),"gen_tok_s_median":round(statistics.median(ge),1),"runs_tokens(p,g)":outs,
 "rss_end":list(hwm()),"sample":o["choices"][0]["message"]["content"][:300]},ensure_ascii=False))
