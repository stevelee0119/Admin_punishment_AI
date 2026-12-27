"""말 읽기 규칙: 질문·가정·모름·고쳐 말하기·달라진 점·행위 나누기 등.

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re

from . import cells as CL, early as EY, when
from .engine_text import _SHORT_YES, _bare, _it, _short_no
from .read_base import _WORD2

# 다른 모듈·시험이 이 모듈 이름으로 부르는 것(정의는 각 조각에 있다)
from .read_act import _act_items
from .read_place import _loc


def _victim_request_items(v: dict, text: str, whole: bool = False) -> list[dict]:
    """피해자의 개최일시 안내 신청 일자·방법(훈령 제27조①, 2026-12-05 사용자 요청). 말에 있는 것만 넣는다.
    whole: 신청 일시·방법만 묻는 질문의 답 — '신청'이라는 낱말이 없어도 답 전체에서 읽는다('전화로요', 2026-12-06)."""
    out = []
    # 문장 끝 마침표에서만 나눈다('2026.12.4'·'2026. 12. 4.'의 마침표는 날짜의 일부, 2026-12-06)
    seg = text if whole else (next((c for c in re.split(r"(?<=[가-힣])[.]\s*|(?<=고)\s+", text) if "신청" in c), "")
                              or (text if "신청" in text else ""))
    if not seg:
        return out
    w = when.parse(seg)
    if w.dates:
        out.append(_it(f"/parties/{v['id']}/schedule_request_date", w.dates[0]))
    word = EY.request_method(seg)  # 매체(서면·전화·문자)가 방식(직접·방문)보다 먼저
    if word:
        out.append(_it(f"/parties/{v['id']}/schedule_request_method", word))
    if out and not CL.val(v["fields"], "schedule_notice"):
        out.append(_it(f"/parties/{v['id']}/schedule_notice", "yes"))
    return out


_V_KEYS = {"statement": "statement_intent", "schedule": "schedule_notice", "result": "result_notice"}
# 남의 말을 전하는 끝맺음(짧은 답 안에서): '-대(요)', '-답니다·-랍니다', '-다고 …', '-다네요', '-다던데요'
_TOLD_END = re.compile(r"(?:대(?:요|여)?|[답랍]니다|[다라]고\s*\S+|[다라](?:네|던데)(?:요)?)[\s.!~]*$")


def _victim_pref_items(v: dict, text: str) -> list[dict]:
    """피해자 권리 고지·진술 의사·일정 안내·결과 통보(`early.victim_prefs`: 주제 낱말이 나온 조각마다 그 조각의 서술어로 읽는다).
    사용자 결정(2026-12-06): 피해자에 관해 무엇이든 읽었으면, 따로 말하지 않은 의사는 빈칸이 아니라 '모름'으로 남긴다.
    아무것도 읽지 못한 말은 저장하지 않는다(다시 묻는다)."""
    vid = v["id"]
    got = EY.victim_prefs(text)
    out: list[dict] = []
    if got.get("rights") in ("yes", "no"):
        out.append(_it(f"/parties/{vid}/rights_notified", got["rights"]))
    both = re.search(r"다\s*원|모두\s*원|둘\s*다", text)
    for k, key in _V_KEYS.items():
        val = got.get(k) or ("yes" if both and k != "statement" else None)
        if val:
            out.append(_it(f"/parties/{vid}/{key}", val, "unknown" if val == "unknown" else "known"))
    have = {i["path"] for i in out}
    out += [i for i in _victim_request_items(v, text) if i["path"] not in have]
    if not out:
        b = _bare(text).strip(" .,!~")
        if len(b) <= 12 and _SHORT_YES.fullmatch(b):       # 짧은 '네'·'아니요': 권리를 알렸는지에 대한 답
            out.append(_it(f"/parties/{vid}/rights_notified", "yes"))
        elif _short_no(text) and not _TOLD_END.search(b):
            # 전해 들은 말끝의 짧은 부정('필요 없대요', '원하지 않는답니다')은 피해자가 한 말이지 '권리를 알렸나요'의 답이 아니다:
            # 무엇을 바라지 않는지 알 수 없어 적지 않고 다시 묻는다(2026-12-07 2차 점검)
            out.append(_it(f"/parties/{vid}/rights_notified", "no"))
    if out:
        have = {i["path"] for i in out}
        out += [_it(f"/parties/{vid}/{key}", None, "unknown") for key in _V_KEYS.values()
                if f"/parties/{vid}/{key}" not in have and not CL.rec(v["fields"], key)]
    return out


_HEAD_JOSA = re.compile(r"(?<=[가-힣]{2})(?:으로|로|에서|에게|에|한테|께)$")
_STEM_JOSA = re.compile(r"(?<=[가-힣]{2})(?:이나|이랑|은|는|이|가|을|를|의|과|와|도|만|나|랑)$")
_LIST_START = re.compile(r"(?:^|\s)(?:1\.|①|예:|예\)|예시)")
_Q_OPEN = "‘'(「[·,"   # 낱말이 이 글자 뒤(또는 띄어 쓴 자리)에서 시작해야 낱말 첫머리다
_Q_NOUN_AFTER = "·’)("  # 낱말 바로 뒤에 오면 그 낱말은 명사다(나열·이름표·괄호 풀이)
_Q_PRED_END = re.compile(r"(?:[어아해에예세나까대래게네가지]요|죠|니다|니까)$")  # 서술어의 끝맺음(낱말 목록이 아니라 어미 꼴)
_Q_CONNECT = "고며면서게"  # 용언의 이음 어미로 끝난 낱말('적고·하며·하면·해서·하게')은 뒤 명사를 꾸미는 명사가 아니다


def _question_words(text: str) -> set[str]:
    """질문 글에서 보기 목록·예시 앞까지의 명사(조사 뗌, 두 글자 이상). 주제어가 칸 이름표에 없는 말로 질문을 가리켰는지 볼 때 쓴다.
    명사는 꼴로 가린다: 조사가 붙어 있던 낱말('군번을'), 가운뎃점·작은따옴표·괄호로 묶인 낱말('휴가·파견', '‘건의’', '(경고장)'),
    그런 명사 바로 앞에 조사 없이 띄어 쓴 낱말('핵심 자료를'의 '핵심').
    용언('알려·주세요·있나요·출력한')과 앞말에 붙은 조사·어미('…”이라고', '…)이나'), 큰따옴표 속 보기 답('“아직 없음”')은
    칸을 가리키는 말이 아니다(2026-12-07 감사: '아까 2생활관이라고 했는데'의 '이라고'가 징계번호 질문을 가리킨 것으로 읽혔다)."""
    body = _LIST_START.split(text or "", maxsplit=1)[0]
    body = re.sub(r"“[^”]*”|\(\s*예\s*[:：)][^)]*\)", " ", body)
    toks: list[tuple[str, bool, int, int]] = []  # (줄기, 명사인가, 시작, 끝)
    for m in _WORD2.finditer(body):
        before = body[m.start() - 1] if m.start() else " "
        if not (before.isspace() or before in _Q_OPEN):
            continue
        w = m.group(0)
        stem = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", w))
        after = body[m.end()] if m.end() < len(body) else " "
        if _Q_PRED_END.search(stem):  # 작은따옴표 속 보기 답('‘없어요’')·물음 끝맺음('…이었나요')은 서술어다
            continue
        toks.append((stem, stem != w or before in "·‘(" or after in _Q_NOUN_AFTER, m.start(), m.end()))
    # 조사 없이 띄어 쓴 낱말이 바로 뒤 명사를 꾸미면 그 명사구의 앞 낱말이다('핵심 자료를', '담당자 의견으로', '그때 소속·직책을').
    # 끝 글자가 관형형(받침 ㄴ·ㄹ: '포함할 핵심', '같은 소속')이나 이음 어미('이름만 적고 파일은')면 용언이라 명사로 보지 않는다.
    nouns = [n for _s, n, _a, _b in toks]
    for k in range(len(toks) - 2, -1, -1):
        stem, noun, _a, end = toks[k]
        last = stem[-1]
        if (not noun and nouns[k + 1] and not body[end:toks[k + 1][2]].strip()
                and (ord(last) - 0xAC00) % 28 not in (4, 8) and last not in _Q_CONNECT):
            nouns[k] = True
    return {t[0] for t, n in zip(toks, nouns, strict=True) if n}
