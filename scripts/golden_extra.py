"""골든 보충 사례 만들기(2026-12-27 질문 단위 재편 0단계).

골든(scripts/golden.py)은 평가 세트의 문장으로 동작이 같은지 본다. 그런데 평가 세트가 다루지 않는 질문(행위 유형별 요소, 서면경고
경로, 되묻기 대기 등)이 3분의 1쯤 된다. 이 도구는 모든 정상 답 경로(평가 세트의 것 + tests/eval/golden_canon_extra.json)를 규칙만으로
걸어 보며 **실제로 물은 질문마다** 흔한 꼴의 답(모름·없음·네·날짜·숫자·딴말·묻는 말)을 넣는 사례를 만든다. 정답(기대값)은 없다 —
구조를 고치기 전과 뒤의 결과가 같은지만 본다. 문장은 모두 가상이다.

쓰는 법:  python -I scripts/golden_extra.py            # tests/eval/golden_extra.json을 다시 만든다(질문을 더하거나 경로를 고친 뒤)
          python -I scripts/golden_extra.py --report   # 질문별로 어느 경로·단계에서 묻는지만 찍는다
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "backend"))

import eval_dialogue as EV  # noqa: E402
import golden as G  # noqa: E402
from app.inference.mock import MockInferenceAdapter  # noqa: E402

OUT = ROOT / "tests/eval/golden_extra.json"  # 질문마다 흔한 꼴의 답
OUT_FLOWS = ROOT / "tests/eval/golden_flows.json"  # 되묻기 대기·고치기·되돌리기 흐름(AI 기록에도 쓴다)
NOW = "2026-12-27T10:00"
# 어느 질문에나 넣어 보는 답: 그 질문의 읽기가 모름·부정·긍정·날짜·숫자·딴말·묻는 말을 어떻게 다루는지 고정한다
GENERIC = [("unk", "모르겠어요."), ("no", "없어요."), ("yes", "네."), ("dt", "2026년 12월 20일 15시요."), ("num", "3"),
           ("wait", "잠깐만요, 확인해 보고 말씀드릴게요."), ("ask", "이건 꼭 적어야 하나요?"), ("later", "나중에 알려 드릴게요.")]
# 되묻기 대기·고치기·되돌리기 등 한 턴으로 만들 수 없는 상태(pre: 같은 자리에서 먼저 하는 말)
FLOWS = [
    {"id": "F-year-26", "variant": "base", "step": 1, "slot": "acts", "pre": ["11월 3일 21시 30분경 2생활관에서 후임 일병인 피해자 A의 뺨을 손바닥으로 2회 때렸어요."], "text": "26"},
    {"id": "F-year-full", "variant": "base", "step": 1, "slot": "acts", "pre": ["11월 3일 21시 30분경 2생활관에서 후임 일병인 피해자 A의 뺨을 손바닥으로 2회 때렸어요."], "text": "2026년이요."},
    {"id": "F-year-unk", "variant": "base", "step": 1, "slot": "acts", "pre": ["11월 3일 21시 30분경 2생활관에서 후임 일병인 피해자 A의 뺨을 손바닥으로 2회 때렸어요."], "text": "모르겠어요."},
    {"id": "F-two-acts", "variant": "base", "step": 1, "slot": "acts", "text": "2026년 11월 3일 21시경 2생활관에서 후임 일병 피해자 A의 뺨을 때렸고, 2026년 11월 5일 14시경 행정반에서 피해자 A에게 욕설을 했어요."},
    {"id": "F-undo", "variant": "base", "step": 1, "slot": "position", "pre": ["운전병이에요."], "text": "취소해 주세요."},
    {"id": "F-edit-rank", "variant": "base", "step": 1, "slot": "number", "text": "계급을 병장으로 바꿔 줘."},
    {"id": "F-edit-place", "variant": "base", "step": 1, "slot": "number", "text": "장소를 3생활관으로 바꿔 줘."},
    {"id": "F-edit-del", "variant": "multi", "step": 1, "slot": "number", "text": "두 번째 일 삭제해 줘."},
    {"id": "F-fix-word", "variant": "base", "step": 1, "slot": "number", "text": "‘손바닥’을 ‘주먹’으로 바꿔 줘."},
    {"id": "F-correction", "variant": "base", "step": 1, "slot": "number", "pre": ["고칠 게 있어요."], "text": "소속은 제3보병대대 2중대예요."},
    {"id": "F-law-q", "variant": "base", "step": 1, "slot": "number", "text": "징계시효는 언제부터 세나요?"},
    {"id": "F-hypo", "variant": "base", "step": 1, "slot": "number", "text": "만약 피해자가 처벌을 원하지 않으면 어떻게 되나요?"},
    {"id": "F-duty-2", "variant": "base", "step": 2, "slot": "duty", "text": "2번이요."},
    {"id": "F-duty-art", "variant": "base", "step": 2, "slot": "duty", "text": "제26조로 해 주세요."},
    {"id": "F-duty-bare", "variant": "base", "step": 2, "slot": "duty", "text": "26조"},
    {"id": "F-duty-sent", "variant": "base", "step": 2, "slot": "duty", "text": "군인은 어떠한 경우에도 구타, 폭언, 가혹행위 및 집단 따돌림 등 사적 제재를 하여서는 아니 된다."},
    {"id": "F-duty-item", "variant": "base", "step": 2, "slot": "duty", "pre": ["제27조"], "text": "4호요."},
    {"id": "F-duty-fact", "variant": "base", "step": 2, "slot": "duty", "text": "후임을 때렸어요."},
    {"id": "F-charge-word", "variant": "base", "step": 2, "slot": "charge", "text": "폭행이요."},
    {"id": "F-charge-pick", "variant": "base", "step": 2, "slot": "charge", "pre": ["폭행이요."], "text": "1"},
    {"id": "F-charge-bad", "variant": "base", "step": 2, "slot": "charge", "text": "품위유지의무위반(언어폭력)으로 해 줘."},
    {"id": "F-mat-dates", "variant": "base", "step": 3, "slot": "material_dates", "text": "피해자 진술서는 12월 2일, 목격자 진술서는 12월 3일이요."},
    {"id": "F-mat-year", "variant": "base", "step": 3, "slot": "material_dates", "pre": ["모두 12월 2일이요."], "text": "26"},
    {"id": "F-change-time", "variant": "base", "step": 4, "slot": "change", "text": "21시 30분이 아니라 22시였어요."},
    {"id": "F-change-place", "variant": "base", "step": 4, "slot": "change", "text": "장소가 2생활관이 아니라 3생활관이었어요."},
    {"id": "F-change-vague", "variant": "base", "step": 4, "slot": "change", "text": "네, 달라진 게 있어요."},
    {"id": "F-change-vague2", "variant": "base", "step": 4, "slot": "change", "pre": ["네, 달라진 게 있어요."], "text": "횟수는 3회였어요."},
    {"id": "F-change-which", "variant": "multi", "step": 4, "slot": "change", "text": "시간이 22시였어요."},
    {"id": "F-change-which2", "variant": "multi", "step": 4, "slot": "change", "pre": ["시간이 22시였어요."], "text": "두 번째요."},
    {"id": "F-change-guess", "variant": "base", "step": 4, "slot": "change", "text": "22시였을 수도 있어요."},
    {"id": "F-decision-auth", "variant": "notreq", "step": 4, "slot": "authority_referral", "text": "아직 결정 안 하셨어요."},
    {"id": "F-confirm", "variant": "base", "step": 4, "slot": "confirm_snapshot", "text": "확정해 주세요."},
    {"id": "F-hearing-part", "variant": "base", "step": 5, "slot": "hearing", "pre": ["12월 15일 14시요."], "text": "2026"},
    {"id": "F-hearing-place", "variant": "base", "step": 5, "slot": "hearing", "text": "장소는 대대 본부 회의실이에요."},
    {"id": "F-hearing-fix", "variant": "base", "step": 5, "slot": "directions", "text": "아, 위원회 시간은 15시로 바뀌었습니다."},
    {"id": "F-deliv-both", "variant": "base", "step": 5, "slot": "notice_delivery", "text": "고지서랑 출석통지서 둘 다 2026년 12월 8일 10시에 줬어요."},
    {"id": "F-deliv-same", "variant": "base", "step": 5, "slot": "attend_delivery", "text": "같이 전달했어요."},
    {"id": "F-deliv-refuse", "variant": "base", "step": 5, "slot": "notice_delivery", "text": "수령을 거부했어요."},
    {"id": "F-members-range", "variant": "base", "step": 5, "slot": "members", "text": "9명이요."},
    {"id": "F-members-absent", "variant": "base", "step": 5, "slot": "members", "text": "5명, 1명 불참이요."},
    {"id": "F-recusal-who", "variant": "base", "step": 5, "slot": "recusal", "text": "인사과장이 피해자의 친척이에요."},
    {"id": "F-reask-3", "variant": "base", "step": 5, "slot": "referral_date", "pre": ["음", "음"], "text": "음"},
    {"id": "F-topic-other", "variant": "base", "step": 5, "slot": "committee", "text": "제3보병대대 징계위원회요. 의결요구일은 2026년 12월 7일이에요."},
    {"id": "F-vote-mismatch", "variant": "base", "step": 6, "slot": "vote", "text": "정직 1월 2표, 근신 10일 1표요."},
    {"id": "F-vote-mismatch2", "variant": "base", "step": 6, "slot": "vote", "pre": ["정직 1월 2표, 근신 10일 1표요."], "text": "5명 중에 군기교육 10일 3표, 근신 10일 2표요."},
    {"id": "F-vote-abstain", "variant": "base", "step": 6, "slot": "vote", "text": "군기교육 10일 3표, 근신 10일 1표, 나머지 한 명은 기권이요."},
    {"id": "F-result-other", "variant": "base", "step": 6, "slot": "decision_result", "text": "아니요, 근신 10일로 의결됐어요."},
    {"id": "F-record-3", "variant": "base", "step": 6, "slot": "record", "text": "왜 때렸냐는 질문에 화가 나서 그랬다고 답함. 최후 진술로 깊이 반성한다고 함. 위원회는 초범인 점을 고려함."},
    {"id": "F-part-counsel", "variant": "base", "step": 6, "slot": "participation", "text": "본인이 출석했고 변호인 김가상도 왔어요."},
    {"id": "F-final-reduce", "variant": "base", "step": 7, "slot": "final", "text": "감경했어요. 2026년 12월 16일이요."},
    {"id": "F-final-defer", "variant": "base", "step": 7, "slot": "final", "text": "유예하기로 했어요."},
    {"id": "F-final-review", "variant": "base", "step": 7, "slot": "final", "text": "심사청구했어요."},
    {"id": "F-legal-notyet", "variant": "base", "step": 7, "slot": "legality", "text": "아직 요청 안 했어요."},
    {"id": "F-deliv8-undel", "variant": "base", "step": 8, "slot": "delivery", "text": "주소 불명으로 전하지 못했어요."},
    {"id": "F-order-note", "variant": "base", "step": 9, "slot": "order", "text": "인사과로 통보하고 2026년 12월 19일에 발령했어요."},
    {"id": "F-edu-full", "variant": "base", "step": 9, "slot": "edu", "text": "2026년 12월 21일 사단 군기교육대에 입교하고 의뢰 공문은 사단 인사처로 보낼게요."},
    {"id": "F-report-full", "variant": "base", "step": 10, "slot": "recipient_report", "text": "연대 법무실로 2026년 12월 22일에 보고했어요."},
    {"id": "F-warn-withdraw", "variant": "x_warning", "step": 7, "slot": "warning_decision", "text": "철회하기로 했어요."},
    {"id": "F-warn-opinion-none", "variant": "x_warning", "step": 7, "slot": "opinion", "text": "의견을 내지 않았어요."},
    {"id": "F-absence-both", "variant": "x_absence", "step": 1, "slot": "leave_time", "text": "14시에 나가서 15시 30분에 돌아왔어요."},
    {"id": "F-absence-start", "variant": "x_absence", "step": 1, "slot": "leave_time", "text": "14시부터요. 복귀 시간은 몰라요."},
    {"id": "F-bac-none", "variant": "x_drunk", "step": 1, "slot": "bac", "text": "측정을 거부했어요."},
    {"id": "F-abuse-word", "variant": "x_abuse", "step": 1, "slot": "specific", "text": "욕설을 했어요."},
    {"id": "F-target-name", "variant": "x_abuse", "step": 1, "slot": "target", "text": "후임병 이가상이요. 말을 안 들어서 그랬대요."},
]
# 같은 질문을 어느 경로에서 넣어 볼지: 앞에 있는 경로를 먼저 쓴다(일이 둘인 경로는 둘째 물음까지)
ORDER = ["base", "x_warning", "x_demote", "x_sexual", "defer", "notreq", "officer", "money", "multi"]


def walk(api, canon: dict) -> list[tuple[int, str]]:
    """정상 답으로 끝까지 걸으며 물은 (단계, 질문) 차례."""
    asked: list[tuple[int, str]] = []
    cid = api.post("/v1/cases")["id"]
    if canon.get("patch"):
        api.patch(cid, canon["patch"])
    for st in range(1, 11):
        msgs = api.post(f"/v1/cases/{cid}/dialogue/start", {"step": st})
        answers, seen = canon["steps"].get(str(st), {}), {}
        for _ in range(EV.MAX_TURNS):
            q = EV._last_question(msgs)  # noqa: SLF001
            if q is None or any(m.get("type") == "step_done" for m in msgs):
                break
            asked.append((st, q["slot"]))
            ans = EV._canon_answer(answers, q["slot"], seen)  # noqa: SLF001
            if ans is None:
                return asked  # 답이 없는 질문에서 이 경로는 끝난다(뒤 단계는 앞 단계를 건너뛴 상태라 그 자리로 다시 갈 수 없다)
            msgs = EV._say(api, cid, st, ans)  # noqa: SLF001
            nq = EV._last_question(msgs)  # noqa: SLF001
            if nq and nq["slot"] == q["slot"] and nq.get("text") == q.get("text") and not any(m.get("type") == "step_done" for m in msgs):
                raise SystemExit(f"정상 답이 처리되지 않음: {st}단계 {q['slot']} ← {ans!r}")
    return asked


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    G.pin_now(NOW)
    canon = G.load_canon()
    names = [n for n in ORDER if n in canon] + sorted(n for n in canon if n not in ORDER)
    where: dict[tuple[int, str], tuple[str, int]] = {}  # (단계, 질문) → (경로, 그 경로에서 물은 횟수)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for name in names:
            api = EV.make(MockInferenceAdapter(), Path(tmp) / name)
            seq = walk(api, canon[name])
            for key in dict.fromkeys(seq):
                n = seq.count(key)
                if key not in where or (n > 1 and where[key][1] == 1):  # 일마다 되풀이되는 경로가 있으면 그쪽에서(둘째 물음까지)
                    where[key] = (name, n)
    if a.report:
        for (st, slot), (name, n) in sorted(where.items()):
            print(f"{st:>2} {slot:<22} {name} ×{n}")
        print(f"질문(단계별) {len(where)}종, 이름 {len({s for _, s in where})}종")
        return 0
    cases = []
    for (st, slot), (name, n) in sorted(where.items()):
        for tag, text in GENERIC:
            cases.append({"id": f"X-{st}-{slot}-{tag}", "variant": name, "step": st, "slot": slot, "text": text})
        if n > 1:  # 둘째 일의 같은 질문: 답이 둘째 일에 적히는지
            for tag, text in GENERIC[:3]:
                cases.append({"id": f"X-{st}-{slot}-{tag}-n2", "variant": name, "step": st, "slot": slot, "nth": 2, "text": text})
    assert len({c["id"] for c in cases + FLOWS}) == len(cases) + len(FLOWS)
    about = "골든 보충 사례(가상 문장, 기대값 없음 — 구조를 고치기 전과 뒤가 같은지만 본다). scripts/golden_extra.py가 만든다."
    for path, rows in ((OUT, cases), (OUT_FLOWS, FLOWS)):
        path.write_text(json.dumps({"about": about, "cases": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUT.name}: {len(cases)}건(질문 {len(where)}종 × {len(GENERIC)} + 둘째 물음), {OUT_FLOWS.name}: {len(FLOWS)}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
