"""이미 입력한 값을 나중에 다른 값으로 말했을 때의 처리를 표로 잰다(2027-01-01 사용자 지시: 기존 정보와 다른 정보의 수정을 정교하게).

항목 × 언제(같은 단계의 뒤 질문 · 그 단계가 끝난 뒤 · 나중 단계) × 어떻게(키보드로 칠 법한 말 5가지)를 모두 조합한다.
판정: 바르게(그 칸만 새 값) / 딴 칸(그 칸은 맞으나 다른 칸도 바뀜) / 잘못(다른 칸만 바뀌거나 그 칸에 틀린 값) / 되물음(바꾸지 않고 어느 것인지·새 값을 물음) / 안 됨(아무것도 안 바뀜)
섞은 말은 지금 질문의 답도 함께 들어가야 바르게다. 가상 값만 쓴다.

  backend/.venv/bin/python -I scripts/eval_updates.py --no-llm [--shard 0/4] [--json 파일] [--items 이름,…]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
_sp = importlib.util.spec_from_file_location("eval_dialogue", ROOT / "scripts" / "eval_dialogue.py")
EV = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(EV)
CANON = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text(encoding="utf-8"))["variants"]["base"]

# (칸 이름으로 부르는 말, 값을 받은 단계, 칸, 새 값을 쓰는 말, 저장될 값, 같은 단계에서 그 뒤의 질문 또는 None)
ITEMS = [
    ("계급", 1, "subject/rank", "병장", "병장", "notice"),
    ("성명", 1, "subject/name", "김나상", "김나상", "notice"),
    ("소속", 1, "subject/unit", "제5보병대대 2중대", "제5보병대대 2중대", "notice"),
    ("직책", 1, "subject/position", "행정병", "행정병", "notice"),
    ("군번", 1, "subject/service_number", "25-71230000", "25-71230000", "notice"),
    ("비위 일자", 1, "act1/date_exact", "2026년 11월 4일", "2026-11-04", "notice"),
    ("비위 시각", 1, "act1/time_text", "20시 10분", "20:10", "notice"),
    ("비위 장소", 1, "act1/location", "3생활관", "3생활관", "notice"),
    ("상대방", 1, "act1/target", "피해자 B(후임 이병)", "피해자 B(후임 이병)", "notice"),
    ("피해자 A 진술서 작성일", 3, "material1/made_date", "2026년 12월 3일", "2026-12-03", None),
    ("징계위원회", 5, "case/committee_name", "제3보병여단 징계위원회", "제3보병여단 징계위원회", "directions"),
    ("징계권자", 5, "case/authority_title", "여단장", "여단장", "directions"),
    ("의결요구일", 5, "case/referral_date", "2026년 12월 6일", "2026-12-06", "directions"),
    ("위원회 개최 일시", 5, "case/hearing_datetime", "2026년 12월 16일 15시", "2026-12-16 15:00", "directions"),
    ("위원회 장소", 5, "case/hearing_place", "여단 소회의실", "여단 소회의실", "directions"),
    ("찾아오는 방법", 5, "case/hearing_directions", "정문 옆 건물 1층", "정문 옆 건물 1층", "notice_special"),
    ("고지서 전달 일시", 5, "case/notice_received_at", "2026년 12월 9일 11시", "2026-12-09 11:00", "notice_special"),
    ("출석통지서 전달 일시", 5, "case/attend_received_at", "2026년 12월 9일 11시", "2026-12-09 11:00", "notice_special"),
    ("위원 수", 5, "member/count", "6명", "6", "notice_special"),
    ("실제 개최 일시", 6, "case/hearing_held_at", "2026년 12월 15일 16시", "2026-12-15 16:00", "admission"),
    ("의결 결과", 6, "case/decision_disposition", "근신 10일", "근신", None),
    ("징계권자 조치일", 7, "case/action_date", "2026년 12월 17일", "2026-12-17", None),
    ("처분일", 8, "case/disposition_date", "2026년 12월 19일", "2026-12-19", "delivery"),
    ("처분서 전달 일시", 8, "case/delivered_at", "2026년 12월 19일 10시", "2026-12-19 10:00", "victim_result"),
    ("명령 통보처", 9, "case/recipient_order", "인사처", "인사처", "order_date"),
    ("입소 예정일", 9, "case/edu_planned_date", "2026년 12월 23일", "2026-12-23", "order_date"),
    ("명령 발령일", 9, "case/order_date", "2026년 12월 20일", "2026-12-20", None),
    ("결과보고 받는 곳", 10, "case/recipient_report", "여단 법무실", "여단 법무실", "report_date"),
    ("최종 결과보고일", 10, "case/report_date", "2026년 12월 23일", "2026-12-23", None),
]
WHENS = ["뒤 질문", "단계 끝", "나중 단계"]


def _j(w: str, pair: str) -> str:
    a, b = pair.split("/")
    c = next((x for x in reversed(w) if "가" <= x <= "힣" or x.isdigit()), "가")
    jong = (ord(c) - 0xAC00) % 28 if "가" <= c <= "힣" else {"0": 21, "1": 8, "3": 16, "6": 1, "7": 8, "8": 8}.get(c, 0)
    return w + (a if jong and not (a == "으로" and jong == 8) else b)


def forms(label: str, new: str, answer: str) -> dict[str, str]:
    return {"서술": f"{_j(label, '은/는')} {new}입니다.",
            "변경됨": f"{_j(label, '이/가')} {_j(new, '으로/로')} 변경되었습니다.",
            "수정 요청": f"{_j(label, '을/를')} {_j(new, '으로/로')} 수정해 주세요.",
            "메모": f"{label} {new}",
            "답+변경": f"{answer.rstrip('.')}. {_j(label, '은/는')} {_j(new, '으로/로')} 변경되었습니다."}


def _answer(step: int, slot: str) -> str:
    a = CANON["steps"][str(step)][slot]
    return a[0] if isinstance(a, list) else a


def place(api, step: int, after: str | None, when: str):
    """(사건, 지금 단계, 지금 질문 칸 또는 None). 그 상황을 만들 수 없으면 None."""
    if when == "뒤 질문":
        return (EV.position(api, CANON, step, after)[0], step, after) if after else None
    last = list(CANON["steps"][str(step)])
    if when == "단계 끝":
        for slot in reversed(last):  # 마지막으로 나오는 질문에 정상 답을 해 단계를 끝낸다
            try:
                cid, _ = EV.position(api, CANON, step, slot)
            except LookupError:
                continue
            msgs = EV._say(api, cid, step, _answer(step, slot))  # noqa: SLF001
            if EV._last_question(msgs) is None:  # noqa: SLF001
                return cid, step, None
        return None
    later = {1: (5, "directions"), 3: (5, "directions"), 5: (7, "final"), 6: (8, "disposition_date"), 7: (8, "disposition_date"),
             8: (9, "order_date"), 9: (10, "remaining")}.get(step)
    return (EV.position(api, CANON, *later)[0], *later) if later else None


# 그 값을 고치면 따라 바뀌는 것이 맞는 칸(기간·파생 기록). 이 밖의 변화는 '딴 칸'
FOLLOW = {"act1/location": {"act1/content", "act1/title"}, "case/decision_disposition": {"case/decision_period", "case/final_disposition", "case/final_period"}, "member/count": None, "case/committee_name": set(),
          "act1/time_text": {"act1/content", "act1/title"}, "act1/date_exact": {"act1/content", "act1/title"},
          "act1/target": {"party1/alias", "party1/known_context", "party1/relation"},
          "subject/rank": {"subject/rank_at_act"}, "subject/unit": {"subject/unit_at_act"}, "subject/position": {"subject/position_at_act"}}


def judge(path: str, want: str, before: dict, after: dict, cur_path_ok: bool | None, allowed: set, asked: bool = False) -> tuple[str, dict]:
    diff = {k: after.get(k) for k in {*before, *after} if before.get(k) != after.get(k)}
    hit = after.get(path) == want or (path == "act1/target" and all(w in str(after.get(path)) for w in ("피해자 B", "후임 이병")))
    stray = {k: v for k, v in diff.items() if k != path and k not in allowed and not k.endswith(("/polished", "/polished_from"))
             and not (path == "member/count" and k.startswith("member")) and k not in (FOLLOW.get(path) or ())}
    if hit and not stray:
        return ("바르게" if cur_path_ok is not False else "답 놓침"), diff
    if hit:
        return "딴 칸", diff
    if not diff and asked:
        return "되물음", diff
    return ("잘못" if (path in diff or stray) else "안 됨"), diff


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--items", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    a = ap.parse_args()
    from app.inference.mock import MockInferenceAdapter  # noqa: PLC0415
    mock = test = MockInferenceAdapter()
    if not a.no_llm:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        test = LlamaAdapter(Path(a.manifest))
        if not test.status().available:
            sys.exit("AI 모델을 쓸 수 없습니다")
    sw = EV.Switch(mock, test)
    i, n = map(int, a.shard.split("/"))
    pick = set(filter(None, a.items.split(",")))
    res: dict = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        api = EV.make(sw, Path(tmp), "wide")
        jobs = [(it, w) for it in ITEMS for w in WHENS if not pick or it[0] in pick]
        for (label, step, path, said, want, after), when in jobs[i::n]:
            for form in ("서술", "변경됨", "수정 요청", "메모", "답+변경"):
                pos = place(api, step, after, when)
                if pos is None or (form == "답+변경" and pos[2] is None):
                    continue
                cid, cur_step, slot = pos
                answer = _answer(cur_step, slot) if slot else ""
                text = forms(label, said, answer)[form]
                before = EV.flatten(api.get(f"/v1/cases/{cid}"))
                allowed, cur_ok = set(), None
                if form == "답+변경":  # 지금 질문의 답이 바꾸는 칸은 정상 답만 말한 사건에서 배운다
                    c2, _s, _q = place(api, step, after, when)
                    b2 = EV.flatten(api.get(f"/v1/cases/{c2}"))
                    EV._say(api, c2, cur_step, answer)  # noqa: SLF001
                    a2 = EV.flatten(api.get(f"/v1/cases/{c2}"))
                    learned = {k: v for k, v in a2.items() if b2.get(k) != v}
                    allowed = set(learned)
                sw.target = sw.test
                try:
                    msgs = EV._say(api, cid, cur_step, text)  # noqa: SLF001
                finally:
                    sw.target = sw.setup
                aft = EV.flatten(api.get(f"/v1/cases/{cid}"))
                if form == "답+변경":
                    cur_ok = all(aft.get(k) == v for k, v in learned.items() if k != path)
                verdict, diff = judge(path, want, before, aft, cur_ok, allowed,
                                      any(m["type"] == "question" and m["payload"].get("slot") == "amend" for m in msgs))
                last = " / ".join(str(m["payload"].get("text"))[:120] for m in msgs if m["role"] == "assistant")[:300]
                res[f"{label}|{when}|{form}"] = {"v": verdict, "text": text, "diff": diff, "msg": last if verdict != "바르게" else ""}
                if a.json:
                    Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(Counter(r["v"] for r in res.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
