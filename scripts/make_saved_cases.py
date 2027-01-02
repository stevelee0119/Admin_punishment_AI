"""배포한 판이 저장한 '처리 중인 사건' 묶음 만들기 → tests/fixtures/saved-cases/<판>.zip (시험 test_saved_cases_0102.py가 새 프로그램으로 연다).

쓰는 법: 릴리스를 낼 때마다 그 커밋의 작업본에서 한 번 만들고, 만든 파일은 고치지 않는다.
  git worktree add --detach <폴더> <릴리스 커밋>
  backend/.venv/bin/python -I scripts/make_saved_cases.py --src <폴더> --name 0.1.560
사건은 평가용 정상 답(tests/eval/dialogue_canon.json)으로 만든 가상 사건이다. 법령 자료는 빼서 작게 만든다(열 때 새 자료가 들어간다).
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests/fixtures/saved-cases"
# (정상 답 경로, 단계, 그 단계에서 멈출 질문)
STOPS = [("base", 1, "acts"), ("base", 2, "charge"), ("base", 3, "materials"), ("base", 4, "violation"), ("base", 5, "hearing"), ("base", 6, "vote"),
         ("base", 7, "final"), ("base", 8, "delivery"), ("base", 9, "edu"), ("base", 10, "remaining"), ("officer", 7, "approval"), ("defer", 8, "delivery"),
         ("multi", 2, "charge"), ("money", 4, "decision"), ("notreq", 4, "not_required_reason")]


def _go_on(api, cid: str, to: int) -> None:
    for step in range(1, to):
        c = api.get(f"/v1/cases/{cid}")
        ev = api.post(f"/v1/cases/{cid}/evaluate", {"step": step, "purpose": "transition"})
        body = {"target_step": step + 1, "expected_revision": c["revision"], "evaluation_id": ev["evaluation_id"]}
        if ev["blockers"]:
            body["exception"] = {"reason": "가상 사건", "result_ids": ev["blockers"]}
        api.post(f"/v1/cases/{cid}/transitions", body)


def _draft_documents(api, cid: str, step: int) -> None:
    """그 단계에서 만들 수 있는 문서의 초안."""
    for d in api.get(f"/v1/cases/{cid}/steps/{step}")["documents"]:
        if d["available"] and d["origin"] != "pending_form":
            api.post(f"/v1/cases/{cid}/documents", {"type_id": d["type_id"], "expected_revision": api.get(f"/v1/cases/{cid}")["revision"]})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", type=Path, default=ROOT)
    ap.add_argument("--name", required=True)
    a = ap.parse_args()
    src = a.src.resolve()
    sys.path[:0] = [str(src / "backend"), str(src / "scripts")]
    os.environ.pop("DA_EMBED_MANIFEST", None)
    import json  # noqa: PLC0415

    import eval_dialogue as EV  # noqa: PLC0415 — 그 판의 평가 도구
    from app.inference.mock import MockInferenceAdapter  # noqa: PLC0415
    canon = json.loads((src / "tests/eval/dialogue_canon.json").read_text("utf-8"))["variants"]
    tmp = Path(tempfile.mkdtemp(prefix="da-saved-"))
    api = EV.make(MockInferenceAdapter(), tmp)
    notes = []
    for variant, step, slot in STOPS:
        cid, _q = EV.position(api, canon[variant], step, slot)
        _go_on(api, cid, step)
        _draft_documents(api, cid, step)
        notes.append({"case": cid, "variant": variant, "step": step, "slot": slot})
    da = api.c.app.state.da
    db = da.require(api.session).db
    for t in ("source_articles_fts", "source_articles_compact_fts", "source_articles", "source_attachments", "content_packages", "idempotency_keys"):
        db.x(f"DELETE FROM {t}")  # noqa: S608 — 위의 표 이름뿐
    for t in ("source_articles_fts", "source_articles_compact_fts"):  # 지운 글의 색인 조각까지 비운다
        db.x(f"INSERT INTO {t}({t}) VALUES ('optimize')")  # noqa: S608
    db._conn.execute("VACUUM")  # noqa: SLF001
    da.lock()
    OUT.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT / f"{a.name}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(p for p in tmp.rglob("*") if p.is_file() and p.parent.name != "logs"):
            z.write(f, f.relative_to(tmp).as_posix())
        z.writestr("cases.json", json.dumps({"password": EV.PASSWORD, "cases": notes}, ensure_ascii=False, indent=1))
    print(f"{OUT / (a.name + '.zip')}: 사건 {len(notes)}건, {(OUT / (a.name + '.zip')).stat().st_size // 1024}KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
