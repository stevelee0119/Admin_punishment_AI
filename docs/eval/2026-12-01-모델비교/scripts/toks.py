import sys, json, re
from llama_cpp import Llama
R="/home/user/admin_punishment_ai"
arts=json.load(open(f"{R}/packages/content/dev-package/articles.json"))
stat=next(a["text"] for a in arts if a["doc_id"]=="LAW_MPA" and a["article_locator"]=="제59조의2")
coll="\n".join(c["input"] for c in json.load(open(f"{R}/tests/eval/rewrite_cases.json"))["cases"])
texts={"statute(LAW_MPA 제59조의2)":stat,"colloquial(rewrite_cases 15 inputs)":coll}
for p in sys.argv[1:]:
    llm=Llama(model_path=p, vocab_only=True, verbose=False)
    for k,t in texts.items():
        n=len(llm.tokenize(t.encode(),add_bos=False)); h=len(re.findall(r"[가-힣]",t))
        print(f"{p.split('/')[-1]}\t{k}\tchars={len(t)}\thangul={h}\ttokens={n}\ttok/100chars={100*n/len(t):.1f}\ttok/100hangul={100*n/h:.1f}\tvocab={llm.n_vocab()}")
