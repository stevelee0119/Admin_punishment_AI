import sys, json
sys.path.insert(0,"/home/user/admin_punishment_ai/backend")
from app.inference import extract as X
from app.inference.kanana import _chat
from llama_cpp import Llama
llm=Llama(model_path=sys.argv[1], n_ctx=2048, n_threads=4, n_gpu_layers=0, verbose=False)
for item,text in [("s01_act_detail","보안구역에서 개인 노트북으로 작전 문서를 촬영했어요."),("s05_ballot","위원은 5명이고 여분은 2장 준비할게요."),("s07_final","표창 공적이 있어 근신 7일로 감경했습니다.")]:
    spec=X.SPECS[item]; llm.reset()
    ch=_chat(llm, X.prompt_for(spec, spec.id), text, 256)
    print(json.dumps({"item":item,"text":text,"finish":ch.get("finish_reason"),"raw":ch["message"]["content"]},ensure_ascii=False))
