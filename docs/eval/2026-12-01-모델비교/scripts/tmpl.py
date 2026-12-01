import sys
from llama_cpp import Llama
from llama_cpp.llama_chat_format import Jinja2ChatFormatter
for p in sys.argv[1:]:
    llm = Llama(model_path=p, vocab_only=True, verbose=False)
    md = llm.metadata
    t = md.get("tokenizer.chat_template")
    eos = llm._model.token_get_text(llm._model.token_eos()); bos = llm._model.token_get_text(llm._model.token_bos())
    f = Jinja2ChatFormatter(template=t, eos_token=eos, bos_token=bos)
    r = f(messages=[{"role":"system","content":"SYS"},{"role":"user","content":"USR"}])
    print("=====", p.split("/")[-1], "bos", repr(bos), "eos", repr(eos), "tmpl_len", len(t))
    print(repr(r.prompt)); print("stop", r.stop)
