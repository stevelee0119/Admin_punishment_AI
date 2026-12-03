"""InvestigationGuideService (PRD §4.4, 의견 6~8).

- 이미 입력된 관련자·행위 연결로만 질문을 추천한다. 없던 인물·연락처를 만들지 않는다.
- 역할별 정형 질문을 기본으로 한다. 유도 질문·진술 강요 표현을 쓰지 않는다.
- 채택·수정·제외는 자유이며, 조사 답변을 앱에 입력하거나 조사 미실시를 위반으로 표시하지 않는다.
- 확정 데이터는 바꾸지 않는다. 사용자가 저장해야 /parties/{id}/questions에 반영된다.
"""
from __future__ import annotations

ROLE_QUESTIONS: dict[str, list[str]] = {
    "피해자": ["피해로 설명하는 내용은 무엇인가요?", "발생 경위와 당시 상황을 말씀해 주세요."],
    "목격자": ["직접 본 행동은 무엇인가요?", "들은 발언이 있다면 무엇인가요?", "시간과 장소를 기억하는 만큼 알려 주세요."],
    "기타": ["사건과 관련해 알고 있는 내용을 말씀해 주세요."],
}


def _v(cell):
    return (cell or {}).get("value")


def suggest(case: dict) -> list[dict]:
    acts = {a["id"]: a for a in case["acts"]}
    out = []
    for p in case["parties"]:
        rel = _v(p["fields"].get("relation"))
        alias = _v(p["fields"].get("alias")) or f"관련자 {p['position']}"
        if rel not in ROLE_QUESTIONS:
            continue
        linked = [i for i in (_v(p["fields"].get("linked_act_ids")) or []) if i in acts]
        saved = _v(p["fields"].get("questions")) or []
        saved_texts = {q["text"] for q in saved}
        basics = [{"text": t, "adopted": True, "source": "basic"} for t in ROLE_QUESTIONS[rel] if t not in saved_texts]
        out.append({
            "party_id": p["id"], "alias": alias, "relation": rel,
            "linked_acts": [{"id": i, "label": f"행위 {acts[i]['position']}" + (f" · {_v(acts[i]['fields'].get('title'))}" if _v(acts[i]["fields"].get("title")) else "")} for i in linked],
            "questions": saved + basics,
            "saved": bool(saved),
        })
    return out
