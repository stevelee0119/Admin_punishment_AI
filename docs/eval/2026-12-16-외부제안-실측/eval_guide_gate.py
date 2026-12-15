"""실험 B(2026-12-16): 교재만 보일 때 AI 문장 고르기(qa.select)로 '답 없음'을 거른다.
사용: python -I eval_guide_gate.py <저장소> <세트> <A.X manifest> <e5 manifest> <결과.json>
봉인 세트(이름에 holdout)는 문장·발췌를 내지 않는다."""
import json, sys, tempfile, time
from pathlib import Path
ROOT = Path(sys.argv[1]); sys.path.insert(0, str(ROOT / "backend"))
from tests.conftest import PASSWORD, make_api  # noqa
from app.retrieval import guide as G, semantic as S  # noqa
from app.dialogue import qa  # noqa
from app.inference.llm import LlamaAdapter  # noqa
cases = json.loads(Path(sys.argv[2]).read_text("utf-8")); sealed = "holdout" in Path(sys.argv[2]).name
api = make_api(Path(tempfile.mkdtemp(prefix="da-gate-")))
api.session = api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
db = api.c.app.state.da.require(api.session).db
sem = S.SemanticSearch(Path(sys.argv[4])); ai = LlamaAdapter(Path(sys.argv[3]))
out = {}
for c in cases:
    src = G.find(db, c["question"], sem, k=2, alone=False)
    ids = [s["id"] for s in src]; exp = set(c["expected"])
    t0 = time.perf_counter(); st = qa.select(ai, c["question"], src)["state"] if src else "none"; dt = time.perf_counter() - t0
    out[c["id"]] = {"kind": c["kind"], "hit": bool(exp & set(ids)), "shown": bool(ids), "state": st, "secs": round(dt, 1)}
    if not sealed:
        print(c["id"], c["kind"], out[c["id"]], c["question"], flush=True)
Path(sys.argv[5]).write_text(json.dumps(out, ensure_ascii=False, indent=0), "utf-8")
ans = [v for v in out.values() if v["kind"] != "none"]; non = [v for v in out.values() if v["kind"] == "none"]
print(f"답 있는 질문 {len(ans)}: 현행 재현율@2 {sum(v['hit'] for v in ans)} → 거르기 뒤 {sum(v['hit'] and v['state'] != 'not_found' for v in ans)}")
print(f"답 없는 질문 {len(non)}: 현행 멈춤 {sum(not v['shown'] for v in non)} → 거르기 뒤 {sum((not v['shown']) or v['state'] == 'not_found' for v in non)}")
ts = sorted(v['secs'] for v in out.values() if v['state'] != 'none'); print("select 시간 중앙값", ts[len(ts)//2] if ts else None, "최대", ts[-1] if ts else None)
print("상태 분포", {k: sum(v['state'] == k for v in out.values()) for k in ('ok','not_found','failed','none')})
