"""6.2 AI 역할 확대 실측(2026-12-12): ② 비위 유형 판정 보조 · ③ 구체화 필요 판정 · ④ 단계 넘는 정보 감지.

사용: backend/.venv/Scripts/python.exe -I scripts/eval_ai_roles.py tests/eval/ai_roles_dev.json [--split dev|holdout] [--no-llm] [--out 결과]
  봉인: ... tests/eval/ai_roles_holdout.json --split holdout
- 세트: 독립 작성자 2명(P·Q)이 지시문(docs/eval/2026-12-12-AI역할확대-실측/작성_지시문.md)만 보고 쓴 1단계 행위 답 120건,
  문장을 보기 전에 id 해시로 3건 중 1건을 봉인(is_holdout). 지시문 2판(DA_PROMPT=v2)은 개발 세트에서 나빠 채택하지 않음.
- AI는 프로그램 어댑터(inference/llm.LlamaAdapter, models/ax4)로 한 번 부른다(세 가지를 한 지시문으로).
- 봉인(split=holdout) 문장·AI 답은 화면에 내지 않는다(합계·사례 id별 판정만).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import os
ROOT = Path(os.environ.get("DA_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT / "backend"))

from app.dialogue import concrete  # noqa: E402
from app.dialogue import frames as frames_mod  # noqa: E402

FRAMED = ("violence", "absence", "drunk_driving", "security", "contact", "gambling", "forgery")
NAMES = {  # 지시문에 보이는 이름 → 코드
    "폭행": "violence", "근무지이탈": "absence", "음주운전": "drunk_driving", "보안위반": "security", "신체접촉": "contact",
    "도박": "gambling", "문서위변조": "forgery", "언어": "speech", "협박": "threat", "괴롭힘": "abuse", "재물": "property", "기타": "other",
}
SYSTEM = """너는 군 징계업무 담당자가 챗봇에 입력한 글(어떤 일이 있었는지에 대한 답)을 읽고 세 가지를 판단한다.

1. 갈래: 글에 들어 있는 비위 행위의 갈래를 아래 이름에서 모두 고른다(없으면 빈 목록).
- 폭행: 사람의 몸에 유형력을 씀(때림·밀침·발로 참·사람에게 물건을 던짐·몸에 고통을 주는 얼차려)
- 근무지이탈: 근무지를 허락 없이 떠남, 무단 외출·이탈, 늦은 출근·복귀
- 음주운전: 술을 마시고 차량·오토바이 등을 운전
- 보안위반: 군사 자료·비밀·보안 구역 관련 위반(무단 촬영·반출·유출·분실·비인가 기기)
- 신체접촉: 원치 않는 신체 접촉
- 도박: 돈이나 재물을 건 도박
- 문서위변조: 문서를 거짓으로 만들거나 고침
- 언어: 말로 한 비위(욕설·모욕·비하·성적 발언)
- 협박: 겁을 주는 말·행동
- 괴롭힘: 지위를 이용한 부당한 지시·사적 심부름·따돌림·강요(유형력 없이)
- 재물: 절도·횡령·사기·금품 수수·부정 수령
- 기타: 위 어디에도 맞지 않는 비위

2. 다시물음: 실제로 한 말이나 행동이 빠지고 평가하는 낱말이나 죄명(폭언·갑질·부적절한 행동·사기 등)만 있으면 "예", 무슨 말·행동을 했는지 드러나 있으면 "아니요".

3. 다른정보: 비위 행위가 아닌 조사·절차 정보(확보한 자료, 피해자의 처벌 의사·합의, 혐의자의 인정·부인, 조사 진행 상황, 평소 평판, 형사 절차)를 말한 부분을 원문 그대로 옮긴 목록. 행위의 일시·장소·상대방·이유·결과는 넣지 않는다. 없으면 빈 목록.

설명 없이 JSON 하나만 출력한다: {"갈래": ["..."], "다시물음": "예" 또는 "아니요", "다른정보": ["..."]}"""

# 2판(개발 세트 1차 결과로만 고침): 다시물음은 '행동이 하나라도 드러나는가'로, 다른정보는 행위 마디를 넣지 않게.
SYSTEM_V2 = SYSTEM.replace(
    """2. 다시물음: 실제로 한 말이나 행동이 빠지고 평가하는 낱말이나 죄명(폭언·갑질·부적절한 행동·사기 등)만 있으면 "예", 무슨 말·행동을 했는지 드러나 있으면 "아니요".""",
    """2. 다시물음: 글에서 실제 행동(몸으로 한 동작, 그대로 옮긴 말, 시킨 일, 가져가거나 받은 물건·돈, 간 곳 등)이 하나라도 드러나면 "아니요". 행동은 없고 죄명이나 평가하는 낱말에 '했다·있었다·심했다' 같은 말만 붙어 있으면 "예".""").replace(
    """3. 다른정보: 비위 행위가 아닌 조사·절차 정보(확보한 자료, 피해자의 처벌 의사·합의, 혐의자의 인정·부인, 조사 진행 상황, 평소 평판, 형사 절차)를 말한 부분을 원문 그대로 옮긴 목록. 행위의 일시·장소·상대방·이유·결과는 넣지 않는다. 없으면 빈 목록.""",
    """3. 다른정보: 비위 행위를 말한 마디(누가 무엇을 했는지와 그 일시·장소·상대방·횟수·금액·이유·결과)는 절대 넣지 않는다. 행위와 따로, 조사하면서 알게 된 사정을 말한 마디만 원문 그대로 옮긴다: 확보한 자료, 피해자의 처벌 의사·합의, 혐의자의 인정·부인, 신고·조사 진행 상황, 평소 평판, 형사 절차. 대부분의 글에는 다른정보가 없으니 그때는 빈 목록.""")
assert SYSTEM_V2 != SYSTEM
if os.environ.get("DA_PROMPT") == "v2":
    SYSTEM = SYSTEM_V2


def is_holdout(item_id: str) -> bool:
    import hashlib
    return int(hashlib.sha256(item_id.encode("utf-8")).hexdigest(), 16) % 3 == 0


def rule(text: str) -> dict:
    k = concrete.kind(text)
    frames = {k} if k in FRAMED else set()
    if frames_mod._CONTACT.search(text):  # noqa: SLF001 — 신체 접촉 요소 질문은 kind와 따로 정규식으로 정한다
        frames.add("contact")
    return {"frames": frames, "clarify": concrete.category(text) is not None, "other": []}


def ai(adapter, text: str) -> tuple[dict | None, float]:
    t0 = time.monotonic()
    try:
        raw = adapter.complete_json(SYSTEM, "입력: " + text + "\n답:", {"required": ["갈래"]}, 200)
    except Exception:  # noqa: BLE001 — 실패하면 규칙만(프로그램과 같은 처리)
        return None, time.monotonic() - t0
    took = time.monotonic() - t0
    frames = {NAMES[n] for n in (raw.get("갈래") or []) if isinstance(n, str) and n in NAMES}
    ask = raw.get("다시물음")
    other = [str(p).strip() for p in (raw.get("다른정보") or []) if isinstance(p, str) and str(p).strip() and str(p).strip() in text]
    return {"frames": frames, "clarify": ask == "예" if ask in ("예", "아니요") else None, "other": other}, took


def overlap(a: str, b: str) -> float:
    """두 구절의 글자 겹침(짧은 쪽 기준, 연속 부분 최장 길이)."""
    from difflib import SequenceMatcher
    m = SequenceMatcher(None, a, b).find_longest_match(0, len(a), 0, len(b))
    return m.size / max(1, min(len(a), len(b)))


def score_frames(rows, key):
    tp = fp = fn = 0
    for r in rows:
        g = set(r["gold_frames"]) & set(FRAMED)
        p = set(r[key]["frames"]) & set(FRAMED)
        tp += len(g & p); fp += len(p - g); fn += len(g - p)
    return {"tp": tp, "fp": fp, "fn": fn, "recall": round(tp / max(1, tp + fn), 3), "precision": round(tp / max(1, tp + fp), 3)}


def score_clarify(rows, key):
    t = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "none": 0}
    for r in rows:
        p = r[key]["clarify"]
        if p is None:
            t["none"] += 1
            p = False
        g = r["gold_clarify"]
        t[("t" if p == g else "f") + ("p" if p else "n")] += 1
    rec = t["tp"] / max(1, t["tp"] + t["fn"]); spec = t["tn"] / max(1, t["tn"] + t["fp"])
    return {**t, "balanced": round((rec + spec) / 2, 3)}


def score_other(rows, key):
    picked = right = gold_n = found = 0
    for r in rows:
        gold, got = r["gold_other"], r[key]["other"]
        picked += len(got); gold_n += len(gold)
        right += sum(1 for p in got if any(overlap(p, g) >= 0.5 for g in gold))
        found += sum(1 for g in gold if any(overlap(p, g) >= 0.5 for p in got))
    return {"picked": picked, "right": right, "gold": gold_n, "found": found,
            "precision": round(right / picked, 3) if picked else None, "recall": round(found / max(1, gold_n), 3)}


def main() -> None:
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("sets", nargs="+")
    ap.add_argument("--split", choices=("dev", "holdout"), default="dev")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    items = [it for s in a.sets for it in json.loads(Path(s).read_text("utf-8"))]
    items = [it for it in items if is_holdout(it["id"]) == (a.split == "holdout")]
    adapter = None
    if not a.no_llm:
        from app.inference.llm import LlamaAdapter
        adapter = LlamaAdapter(ROOT / "models/ax4/model-manifest.json")
        assert adapter.status().available, adapter.status().reason
    rows, times = [], []
    for it in items:
        row = {"id": it["id"], "gold_frames": it["frames"], "gold_clarify": bool(it["needs_clarify"]), "gold_other": it["other_info"],
               "rule": rule(it["text"])}
        if adapter is not None:
            got, took = ai(adapter, it["text"])
            times.append(took)
            row["ai_raw_failed"] = got is None
            row["ai"] = got or {"frames": set(), "clarify": None, "other": []}
            rl = row["rule"]
            row["union"] = {"frames": rl["frames"] | row["ai"]["frames"],
                            "clarify": rl["clarify"] or bool(row["ai"]["clarify"]), "other": row["ai"]["other"]}
        rows.append(row)
        if a.split == "dev":
            show = {k: (sorted(v["frames"]), v["clarify"], v["other"]) for k, v in row.items() if k in ("rule", "ai", "union")}
            print(it["id"], it["text"], "| 정답", sorted(set(it["frames"])), it["needs_clarify"], it["other_info"], "|", show, flush=True)
    keys = ["rule"] + (["ai", "union"] if adapter is not None else [])
    summary = {"split": a.split, "n": len(rows)}
    for k in keys:
        summary[k] = {"frames": score_frames(rows, k), "clarify": score_clarify(rows, k), "other": score_other(rows, k)}
    if times:
        summary["latency"] = {"median": round(statistics.median(times), 1), "max": round(max(times), 1),
                              "failed": sum(r.get("ai_raw_failed", False) for r in rows)}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if a.out and a.split == "dev":  # 개발 세트만 문장과 함께
        texts = {it["id"]: it["text"] for it in items}
        Path(a.out + ".cases.json").write_text(json.dumps(
            [{**r, "text": texts[r["id"]]} for r in rows], ensure_ascii=False, indent=1, default=sorted), "utf-8")
    if a.out:  # 사례별 판정(봉인도 문장 없이 id·정오만)
        out = []
        for r in rows:
            d = {"id": r["id"]}
            for k in keys:
                g = set(r["gold_frames"]) & set(FRAMED)
                p = set(r[k]["frames"]) & set(FRAMED)
                d[k] = {"frames_ok": g == p, "clarify_ok": bool(r[k]["clarify"]) == r["gold_clarify"]}
            out.append(d)
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
