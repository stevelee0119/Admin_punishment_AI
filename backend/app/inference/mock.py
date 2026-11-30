"""MockInferenceAdapter — development 프로필 전용 (구현순서 지시 4).

실제 모델이 아니다. 화면·확인 카드·revision 흐름을 개발하기 위한 결정론적 규칙 기반 추출기이며
UI와 후보 기록에 `개발용 Mock`으로 표시된다. 운영 빌드에서는 생성되지 않는다.
"""
from __future__ import annotations

import re

from .base import AdapterStatus, Candidate, Extraction

BUILD_ID = "mock-dev-0.1"
_RANKS = ("이병", "일병", "상병", "병장")
_DATE = re.compile(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일|(\d{4})-(\d{2})-(\d{2})")
_CORR = re.compile(r"(\d{1,2})일이\s*아니라\s*(\d{1,2})일")
_RANK_NAME = re.compile(r"(" + "|".join(_RANKS) + r")\s+([가-힣]{2,4})(?=[\s,.이은는입]|$)")
_UNIT = re.compile(r"(제?\d+[가-힣]*(?:대대|중대|여단|사단|연대|대))")
_QUESTION = re.compile(r"[^.?!]*(?:\?|나요|까요|인가요|습니까|어떻게)[^.?!]*\??")
_HYPOTHETICAL = re.compile(r"^\s*(만약|가령|예를 들어|예컨대)")


class MockInferenceAdapter:
    def status(self) -> AdapterStatus:
        return AdapterStatus(True, BUILD_ID, "mock", "개발용 Mock 추출기(실제 AI 아님)")

    def complete_json(self, system: str, user: str, schema: dict, max_tokens: int = 320) -> dict:
        """개발용: 근거 [1]의 첫 문장을 그대로 '정리'로 돌려준다(실제 AI 아님)."""
        import re  # noqa: PLC0415
        m = re.search(r"\[1\][^\n]*\n([^\n]+)", user or "")
        if not m:
            return {"found": False, "answer": "", "used": []}
        first = re.split(r"(?<=다\.)\s", m.group(1).strip())[0][:200]
        return {"found": True, "answer": f"근거 [1]에 이렇게 적혀 있어요: {first} [1]", "used": [1]}

    def extract(self, text: str, context: dict) -> Extraction:
        q = _QUESTION.search(text)
        question_text = q.group(0).strip() if q else None
        fact_part_end = q.start() if q else len(text)
        cands: list[Candidate] = []
        unanswered: list[str] = []
        clarification = None
        intent_facts = False

        if _HYPOTHETICAL.match(text):
            # 가정·예시 문장은 대상자 사실로 저장하지 않는다(PRD §9.2, AT-05).
            return Extraction("question" if question_text else "ambiguous", [], [], None, question_text or text)

        corr = _CORR.search(text)
        if corr:
            intent_facts = True
            act = _single_exact_act(context)
            if act is None:
                clarification = "어느 행위의 날짜인지, 연·월을 함께 알려주세요."
            else:
                y, m, _d = act["date"].split("-")
                new = f"{y}-{m}-{int(corr.group(2)):02d}"
                if int(_d) != int(corr.group(1)):
                    clarification = f"현재 저장된 행위일은 {act['date']}입니다. 정정할 날짜를 다시 알려주세요."
                else:
                    cands.append(Candidate(f"/acts/{act['id']}/date_exact", new, corr.group(0), corr.start(), corr.end()))
            return Extraction("mixed" if question_text else "correction", cands, unanswered, clarification, question_text)

        facts = text[:fact_part_end]
        for m in _RANK_NAME.finditer(facts):
            cands.append(Candidate("/subject/rank", m.group(1), m.group(1), m.start(1), m.end(1)))
            cands.append(Candidate("/subject/name", m.group(2), m.group(2), m.start(2), m.end(2)))
            intent_facts = True
            break
        um = _UNIT.search(facts)
        if um:
            cands.append(Candidate("/subject/unit", um.group(1), um.group(1), um.start(1), um.end(1)))
            intent_facts = True
        dm = _DATE.search(facts)
        if dm:
            if dm.group(1):
                iso = f"{dm.group(1)}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}"
            else:
                iso = f"{dm.group(4)}-{dm.group(5)}-{dm.group(6)}"
            cands.append(Candidate("/acts/+/date_mode", "exact", dm.group(0), dm.start(), dm.end()))
            cands.append(Candidate("/acts/+/date_exact", iso, dm.group(0), dm.start(), dm.end()))
            intent_facts = True
            rest = facts[dm.end():]
            loc = re.match(r"\s*(.{1,30}?)에서", rest)
            if loc:
                s = dm.end() + loc.start(1)
                cands.append(Candidate("/acts/+/location", loc.group(1).strip(), loc.group(1), s, s + len(loc.group(1))))
                after = dm.end() + loc.end()
                body = facts[after:].strip().rstrip(".")
                if body:
                    bs = facts.index(body, after)
                    cands.append(Candidate("/acts/+/content", body, body, bs, bs + len(body)))
            else:
                unanswered.append("장소")
        if not intent_facts:
            intent = "question" if question_text else "ambiguous"
        else:
            intent = "mixed" if question_text else "facts"
        return Extraction(intent, cands, unanswered, clarification, question_text)


def _single_exact_act(context: dict):
    acts = [a for a in context.get("acts", []) if a.get("date")]
    return acts[0] if len(acts) == 1 else None
