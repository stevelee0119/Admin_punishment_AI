"""4단계 '달라진 점'을 AI가 읽는다(2026-12-13 사용자 지시: 규칙이 읽지 못한 말에 같은 문구로만 되묻지 않게).

규칙(`revise.read`·엔진의 꼴 규칙)이 고칠 곳을 찾지 못한 말만 A.X에게 보인다. AI는 지금 행위 기록과 담당자의 말을 보고
판단 하나와 고칠 구절을 낸다. **반영은 코드가 검증한 것만**:
- '원래' 구절이 그 일의 기록에 글자 그대로 있어야 한다(띄어쓰기 차이만 허용).
- '새' 구절의 낱말은 담당자의 말이나 '원래' 구절에서 온 것이어야 한다(낱말 첫 음절이 담당자 말의 낱말 첫머리에 있음),
  숫자는 담당자 말·원래 구절에 있는 수(한글 수 '세 번'은 3)만.
- 날짜·시각은 AI로 고치지 않는다(일시 칸과 어긋나지 않게 규칙 경로가 맡음).
검증에 걸리거나 AI가 무엇을 고칠지 모르겠다고 하면 저장하지 않는다. 그때도 같은 문구로 되묻지 않고 그 말에 맞는 응답을 한다
(어느 구절을 찾지 못했는지, 새 행위로 보이는지, AI가 만든 구체적인 되물음).
"""
from __future__ import annotations

from typing import Callable
import re

from ..domain.util import squash as _squash
from .change_check import Reading, TEXT_KEYS, _drop, _replace, _retime_text, _val, check, record_lines
from .change_words import TIME_KEYS, _JOSA, _NUM_KO, _sino_said
from . import revise_values


SYSTEM = """너는 군 징계 사건의 혐의사실 기록을 조사 결과에 맞게 고치는 일을 돕는다.
담당자가 "조사해 보니 처음 말씀과 달라진 점이 있나요?"에 답한 말과 지금 기록을 보고 판단한다.

판단(하나):
- 고침: 기록의 어떤 구절을 바꾸거나, 더하거나, 빼면 된다.
- 없음: 달라진 점이 없다.
- 새행위: 기록에 없는 별도의 행위(다른 날·다른 일)를 더 말한다.
- 불명: 말만으로는 무엇을 어떻게 고칠지 알 수 없다.
- 확인중: 어떤 사실이 아직 확인되지 않았거나 확인하는 중이라 고칠지 정하지 않았다(가능성·짐작으로만 말함). 확인되지 않았다며 빼라고 하면 확인중이 아니라 고침(빼기)이다.
- 보류: 나중에 답하겠다는 말이다.
- 모름: 달라진 점이 있는지 아직 모른다고만 했다.
- 질문: 프로그램에 묻는 말이다.
- 경과: 혐의자가 한 일이 아니라 조사·처리의 경과(수사기관·군사경찰 통보, 보고, 진술을 받음, 조사 일정)나 혐의사실과 관계없는 말이다. 혐의사실은 고치지 않는다. 달라진 점이 없다는 뜻도 아니다.

고침이면 "고칠것" 목록에 {"일": 번호, "원래": "...", "새": "..."}를 넣는다.
- 원래: 기록에 있는 구절을 글자 그대로 짧게(바뀌는 낱말과 그 앞뒤 낱말 하나 정도).
- 새: 그 자리에 들어갈 구절. 담당자가 말한 낱말을 쓰고 기록의 문체(조사·끝맺음)에 맞춘다. 담당자의 말투('~하겠습니다', '~래요')는 쓰지 않고, 횟수는 '1회'처럼 쓴다. 말하지 않은 내용을 지어내지 않는다.
- 더할 때는 원래에 붙일 자리의 구절을, 새에 그 구절과 더할 말을 함께 쓴다.
- 담당자가 빼라고 하거나 사실이 아니라고·확인되지 않았다고 한 구절은 원래에 그 구절을 쓰고 새는 비워 둔다("새": "").
- '다른 장소'처럼 무엇으로 바뀌었는지 말하지 않았으면 고침이 아니라 불명이다.
- 시각이 달라졌으면 원래에 기록의 시각 구절을, 새에 바뀐 시각을 기록과 같은 꼴(24시간, 예: '13시 30분경')로 쓴다. 날짜는 고치지 않는다.
- 일이 여럿인데 어느 일인지 말에서 알 수 없으면 고침이 아니라 불명이다.
불명·새행위면 "물음"에 담당자에게 되물을 질문 한 문장을 쓴다(그 말에 맞게, 무엇을 알려 주면 되는지 구체적으로).

보기(다른 사건):
기록: 1. 내용: 2026년 5월 2일 23시경 부대 앞 도로에서 술에 취한 상태로 승용차를 운전했음
담당자 말: 승용차가 아니라 회사 트럭이었대요
답: {"판단": "고침", "고칠것": [{"일": 1, "원래": "승용차를", "새": "회사 트럭을"}], "물음": ""}
담당자 말: 혈중알코올농도 말고도 좀 다른 게 있어요
답: {"판단": "불명", "고칠것": [], "물음": "어느 부분이 달라졌나요? 운전한 차량이나 장소처럼 바뀐 내용을 알려 주세요."}
담당자 말: 운전한 건 11시가 아니라 10시 반부터였대요
답: {"판단": "고침", "고칠것": [{"일": 1, "원래": "23시경", "새": "22시 30분경"}], "물음": ""}
담당자 말: 차종이 트럭이었을 수도 있는데 아직 확인하는 중이에요
답: {"판단": "확인중", "고칠것": [], "물음": ""}
담당자 말: 부대 앞 도로라는 건 확인이 안 됐대요, 빼 주세요
답: {"판단": "고침", "고칠것": [{"일": 1, "원래": "부대 앞 도로에서", "새": ""}], "물음": ""}

설명 없이 JSON 하나만 출력한다: {"판단": "...", "고칠것": [...], "물음": "..."}"""
Asker = Callable[[str], "dict | None"]


def _changed_span(old: str, new: str) -> tuple[str, str]:
    """옛·새 구절에서 앞뒤 같은 어절을 떼고 남은 부분('휴대전화로 온라인 도박을' → '사지방 PC로 온라인 도박을'이면
    ('휴대전화로', '사지방 PC로')). 어절 끝 조사만 다른 것은 같은 어절로 보지 않는다."""
    a, b = (old or "").split(), (new or "").split()
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    j = 0
    while j < len(a) - i and j < len(b) - i and a[len(a) - 1 - j] == b[len(b) - 1 - j]:
        j += 1
    return " ".join(a[i:len(a) - j]), " ".join(b[i:len(b) - j])


def items(r: Reading, path_of: Callable[[str, str], str]) -> list[dict]:
    """검증한 고칠 것 → 칸 값 바꾸기(그 구절이 든 사실 칸 모두)."""
    out: dict[str, str] = {}
    for e in r.edits:
        a = e["act"]
        for k in TEXT_KEYS:
            path = path_of(a["id"], k)
            cur = out[path] if path in out else _val(a["fields"], k)
            if not cur:
                continue
            if not e["new"] and _squash(_JOSA.sub("", e["old"])) == _squash(cur):  # 칸 값 통째로 빼기 → 모름
                out[path] = None
                continue
            got = _replace(cur, e["old"], e["new"]) if e["new"] else _drop(cur, e["old"])
            if not got and k not in ("content", "specific", "act_sentence", "title", "circumstance"):
                # 짧은 칸(장소·대상·수단·금액)은 조사를 뗀 값끼리('2생활관에서' → '화장실에서'면 장소 '2생활관' → '화장실')
                o2, n2 = _JOSA.sub("", e["old"]), _JOSA.sub("", e["new"])
                if o2 and n2 and o2 != n2:
                    got = _replace(cur, o2, n2)
            if got and got != cur:
                out[path] = got
        removed, added = _changed_span(e["old"], e["new"])
        core = _squash(_JOSA.sub("", removed))
        for k in ("location", "target", "means", "amount"):  # 바뀐 부분이 짧은 칸 값 그대로이면 그 칸도 맞춘다
            path = path_of(a["id"], k)
            if path in out or not core:
                continue
            cur = _val(a["fields"], k)
            if cur and _squash(cur) == core:
                out[path] = _JOSA.sub("", added).strip() or None
        for a_t, b_t in e.get("times") or []:  # 검증된 시각 고침은 그 시각이 적힌 모든 자리에(시각 칸·문장 속 '14시경')
            for k in TIME_KEYS:
                path = path_of(a["id"], k)
                cur = out[path] if path in out else _val(a["fields"], k)
                if cur and a_t in cur:
                    out[path] = cur.replace(a_t, b_t)
            for k in ("content", "specific", "act_sentence", "title"):
                path = path_of(a["id"], k)
                cur = out[path] if path in out else _val(a["fields"], k)
                if cur:
                    got = _retime_text(cur, a_t, b_t)
                    if got != cur:
                        out[path] = got
    return [{"path": p, "value": v, "knowledge_state": "known" if v else "unknown"} for p, v in out.items()]


def unused_values(acts: list[dict], r: Reading, said: str) -> list[str]:
    """말 속 시각·금액·횟수 가운데 고침에도 지금 기록에도 없는 것(오후로 읽은 시각은 같은 값)."""
    blob = record_lines(acts) + " " + " ".join(f"{e.get('new', '')} {' '.join(b for _, b in e.get('times') or [])}" for e in r.edits)
    out = []
    for kind in ("time", "amount", "count"):
        have = {x.canon for x in revise_values.tokens(blob, kind)}
        for t in revise_values.tokens(_sino_said(said), kind):
            if t.weak or t.canon in have or (kind == "time" and revise_values._pm(t.canon) in have):  # noqa: SLF001
                continue
            out.append(t.raw)
    have = {x.canon for x in revise_values.tokens(blob, "count")}
    for m in _HITS.finditer(said):  # 때린 횟수를 '다섯 대'로 말한 꼴('N대'는 횟수 칸에 'N회'로 적는다)
        v = int(m.group(1)) if m.group(1).isdigit() else _NUM_KO.get(m.group(1))
        if v and v not in have and m.group(0) not in out:
            out.append(m.group(0))
    return out


_HITS = re.compile(r"(\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*대(?=\s*(?:를|을|나|정도|쯤|씩|때|맞|더)|\s*$|\s)")


def ask_with(complete_json, acts: list[dict], said: str) -> Reading | None:
    """AI에게 묻는다. 호출이 실패하면 None(예전 규칙 응답)."""
    user = "기록:\n" + record_lines(acts) + "\n담당자 말: " + said + "\n답:"
    try:
        r = check(acts, complete_json(SYSTEM, user, {"required": ["판단"]}, 320), said)
        if r.hint and not r.edits:  # 코드 검사에 걸린 까닭을 알려 주고 한 번 더(검증 → 다시 묻기)
            r2 = check(acts, complete_json(SYSTEM, user + " (앞 답의 문제: " + r.hint + ")\n답:", {"required": ["판단"]}, 320), said)
            if r2.edits or r2.kind != "고침":
                r = r2
            elif r.unsure:  # 다시 물어도 고치려 한다: 확인되지 않은 말이므로 '확인중'으로 둔다
                r.kind = "확인중"
        elif r.edits:
            left = unused_values(acts, r, said)
            if left:  # 말한 값 일부를 빠뜨렸다: 그 값을 짚어 한 번 더 — 더 많이 반영한 답만 받는다
                hint = f"담당자 말의 ‘{'’, ‘'.join(left)}’도 기록에 반영해야 해요. 빠뜨린 값까지 모두 고칠것에 넣으세요."
                r2 = check(acts, complete_json(SYSTEM, user + " (앞 답의 문제: " + hint + ")\n답:", {"required": ["판단"]}, 320), said)
                if r2.edits and len(unused_values(acts, r2, said)) < len(left):
                    r = r2
    except Exception:  # noqa: BLE001 — 모델 오류·대기 상한 초과는 규칙 결과로
        return None
    return r
