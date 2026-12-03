import sys, time
from llama_cpp import Llama
t=time.time()
try:
    llm=Llama(model_path=sys.argv[1], n_ctx=2048, n_threads=4, n_gpu_layers=0, verbose=False)
    print("OK load", round(time.time()-t,1), "chat_format", llm.chat_format)
    md=llm.metadata
    for k in sorted(md):
        if any(x in k for x in ("head_count","block_count","embedding_length","general.architecture","context_length","key_length","sliding")): print(k, md[k])
    out=llm.create_chat_completion(messages=[{"role":"system","content":"한 문장으로 답하라."},{"role":"user","content":"대한민국의 수도는?"}],temperature=0,max_tokens=40)
    print(repr(out["choices"][0]["message"]["content"]))
except Exception as e:
    print("FAIL", type(e).__name__, e)
