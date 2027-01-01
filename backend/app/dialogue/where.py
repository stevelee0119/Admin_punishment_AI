"""행위 장소를 AI가 고른다(2026-12-27). '…에서'가 행위가 일어난 곳인지, 떠난 곳·상태·출처인지는 뜻을 봐야 갈린다
('생활관에서 나와 …'와 '생활관에서 누워 …'는 꼴이 같다) — 낱말 목록을 만들지 않고 AI가 문맥으로 고른다.
- AI는 문장에 적힌 장소 구절 또는 '없음'만 낸다. 코드는 그 구절이 원문에서 '에서' 바로 앞에 글자 그대로 있는지만 확인한다.
- AI가 없거나 답이 검사에 걸리면 규칙(engine_read._loc) 결과를 쓴다.
"""
from __future__ import annotations

import re

from . import trace as TR

NONE = "없음"

SYSTEM = """너는 군 징계업무 담당자가 쓴 비위 행위 한 문장에서, 그 비위 행위가 실제로 일어난 장소를 고른다.

방법:
- 먼저 그 비위 행위(때림·욕설·무단이탈·음주운전·도박·절도 등)가 무엇인지 생각하고, 그 행위를 한 곳만 고른다.
- '에서' 앞에 적힌 장소 이름을 글자 그대로 옮긴다. 이름은 앞에서부터 이어진 전체를 옮긴다.
- 때에는 그 행위를 한 날짜·시각·시기를 나타내는 말을 글자 그대로 옮긴다. 없으면 "없음".
- 이름 앞에 꾸미는 말이 붙어 있으면 꾸미는 말의 처음부터 통째로 옮긴다. 때를 나타내는 말은 장소에 넣지 않는다.
- 떠나거나 나온 곳, 상태·상황, 말·자료의 출처, 수량의 범위는 행위 장소가 아니다.
- '에서'가 여럿이면 비위 행위를 한 곳 하나만 고른다. 행위 장소가 적혀 있지 않으면 "없음".

보기:
문장: 매점에서 산 술을 어두운 창고 뒤편에서 마셨습니다 → {"때": "없음", "장소": "어두운 창고 뒤편"}
문장: 막사에서 빠져나가 밤새 돌아오지 않았음 → {"때": "없음", "장소": "없음"}
문장: 어제 저녁 본관 2층 휴게실에서 앉아 화투를 쳤대요 → {"때": "어제 저녁", "장소": "본관 2층 휴게실"}

설명 없이 JSON 하나만 출력한다: {"때": "...", "장소": "..."}"""


def vet(raw: dict | None, text: str) -> tuple[bool, str | None]:
    """(받을 수 있는가, 장소). '없음'이면 (True, None). 원문에서 '에서' 바로 앞, 낱말 첫머리부터 적힌 구절만 받는다."""
    said = str((raw or {}).get("장소") or "").strip().strip("‘’'\"“”")
    if said.rstrip(".") == NONE:
        return True, None
    said = re.sub(r"\s*에서$", "", said)
    if not said:
        return False, None
    pat = r"\s*".join(re.escape(w) for w in said.split())
    m = re.search(r"(?<!\S)(" + pat + r")에서", text)
    return (True, re.sub(r"\s+", " ", m.group(1))) if m else (False, None)


def choose(raw: dict | None, text: str) -> tuple[bool, str | None]:
    """AI는 '어느 곳인지'를, 이름이 어디서 시작하는지는 형태소 경계가 정한다: 모델은 긴 이름의 앞을 잘라 적는 일이 있다
    ('서울 마포구 … 나루빌딩 노래방' → '나루빌딩 노래방'). 같은 '…에서' 앞에 체언으로 이어진 이름이 더 있으면 붙이고,
    AI가 '때'로 적은 말은 뺀다. 꾸미는 말을 떼고 적었으면 장소를 정하지 않는다 — 이름만 떼어 내면 남은 말이 다른 명사에 붙어
    문장이 깨진다('비좁은 차량 뒷좌석에서 후임의 …' → '비좁은 후임의 …')."""
    from . import morph as M  # noqa: PLC0415
    took, said = vet(raw, text)
    if not took:
        TR.dropped("where", "원문에 없음")
    if not took or said is None:
        return took, said
    m = re.search(r"(?<!\S)" + r"\s*".join(re.escape(w) for w in said.split()) + "(?=에서)", text)
    start = m.start()
    if M.on("c"):
        at = M.place_start(text, m.end())
        if at is not None and at < start:
            when = str((raw or {}).get("때") or "").strip()
            t = text.find(when) if when and when != NONE else -1
            while at < start and t >= 0 and at < t + len(when):  # '취침 소등 뒤 생활관' — AI가 때로 적은 낱말은 이름이 아니다
                nxt = re.compile(r"\s\S").search(text, at)
                at = nxt.start() + 1 if nxt else start
            start = min(at, start)
        if M.modified_before(text, start):
            return True, None
    return True, re.sub(r"\s+", " ", text[start:m.end()])


def ask_with(complete_json, text: str) -> tuple[bool, str | None]:
    """AI에게 묻는다. 호출이 실패하거나 검사에 걸리면 (False, None) — 규칙 결과를 쓴다."""
    try:
        raw = complete_json(SYSTEM, "문장: " + text + "\n답:", {"required": ["장소"]}, 120)
    except Exception:  # noqa: BLE001 — 모델 오류·대기 상한 초과는 규칙 결과로
        TR.dropped("where", "호출 실패")
        return False, None
    return choose(raw, text)


def asker(complete_json):
    """한 턴 동안 쓰는 묻는 함수: 같은 글을 두 번 읽는 경로에서도 AI는 한 번만 부른다."""
    seen: dict[str, tuple[bool, str | None]] = {}

    def ask(text: str) -> tuple[bool, str | None]:
        if text not in seen:
            seen[text] = ask_with(complete_json, text)
        return seen[text]
    return ask
