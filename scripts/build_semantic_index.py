"""의미 검색 색인 만들기(RAG 개선안 C). 근거 조문 조각마다 e5 벡터를 미리 계산해 둔다(운영 PC에서 처음 질문할 때 수 분 걸리지 않게).

입력: 개발 자료 패키지(임시 암호화 DB에 설치), models/e5/model-manifest.json
출력: packages/content/semantic-index/{index.json, vectors.npy}  (float16, 조각 글자 해시로 찾음)
사용: backend/.venv/bin/python -I scripts/build_semantic_index.py
자료(articles.json)를 바꾸면 다시 만든다. 색인에 없는 조각은 운영 중 질문 때 일부만 새로 계산한다(retrieval/semantic.py).
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import numpy as np  # noqa: E402

from app.retrieval import answer as A  # noqa: E402
from app.retrieval import semantic as S  # noqa: E402
from tests.conftest import PASSWORD, make_api  # noqa: E402

OUT = ROOT / "packages/content/semantic-index"


def main() -> int:
    import argparse  # noqa: PLC0415
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(ROOT / "models/e5/model-manifest.json"))
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    manifest, out = Path(a.manifest), Path(a.out)
    api = make_api(Path(tempfile.mkdtemp(prefix="da-semidx-")))
    api.session = api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    db = api.c.app.state.da.require(api.session).db
    rows = [r for r in db.q("SELECT * FROM source_articles WHERE doc_id IN (%s)" % ",".join("?" * len(A.LEGAL_DOCS)), A.LEGAL_DOCS)
            if (r["chapter"] or "") not in A.EXCLUDED_CHAPTERS]  # 시행예정·실효 판 모두(날짜가 바뀌어도 쓰게)
    cs = S.chunks(rows)
    uniq = {}
    for _aid, t in cs:
        uniq.setdefault(S.text_key(t), t)
    s = S.SemanticSearch(manifest, index_dir=Path(tempfile.mkdtemp()), n_batch=512)  # 색인은 조각 전체(최대 400자)를 쓴다
    t0 = time.time()
    keys = list(uniq)
    vecs = s._vecs([s.pp + uniq[k] for k in keys])  # noqa: SLF001
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "vectors.npy", vecs.astype("float16"))
    m = json.loads(manifest.read_text("utf-8"))
    (out / "index.json").write_text(json.dumps({"model_id": m["model_id"], "source_revision": m["source_revision"], "quantization": m["quantization"],
                                                "model_sha256": m["sha256"], "chunks": len(keys),
                                                "keys": keys, "note": "조각 글자 sha256 앞 24자 → vectors.npy 행"}, ensure_ascii=False), "utf-8")
    print(f"조각 {len(keys)}개, {time.time() - t0:.0f}초, {(out / 'vectors.npy').stat().st_size // 1024}KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
