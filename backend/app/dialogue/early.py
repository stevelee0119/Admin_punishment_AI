"""2~4단계 답 읽기 보강(2026-12-06, 새 개발 세트에서 찾은 일반 결함).

문장 목록이 아니라 꼴로 읽는다. 이 모듈의 읽기 함수는 글만 본다(사건 정보는 엔진이 넣는다).
- victim_prefs  : 피해자 권리 고지·진술 의사·일정 안내·결과 통보 — 주제 낱말이 나온 조각마다 그 조각의 서술어로 긍정·부정을 읽는다
- crime_status  : 형사처벌·변상 진행 — 형사·변상을 말한 마디의 끝맺음(없다 / 모른다 / 그 밖은 진행 내용)으로 읽는다
- execution     : 집행 여건 — 모든 마디가 '없다'로 끝나면 지장 없음, 아니면 사정 있음
- request_method: 개최일시 안내 신청 방법 — 매체(서면·전화·문자)가 방식(직접·방문)보다 먼저
- material_tidy : 자료 목록 답에서 말머리·끝 서술어·합계를 뗀다
"""
from __future__ import annotations

import re

from . import shape as SH
from .early_material import _DEICTIC
from .polarity import _END, neg, neg_end, rejected_after


# ---------- 개최일시 안내 신청 방법 ----------
_MEDIUM = re.compile(r"서면|문서|신청서|전화|문자|메시지|메신저|카톡|카카오톡|이메일|전자\s*우편|메일|팩스|구두|말로")
_MANNER = re.compile(r"직접|방문|대면")
_METHOD_WORD = {"문서": "서면", "신청서": "서면", "말로": "구두", "카톡": "메신저(카카오톡)", "카카오톡": "메신저(카카오톡)", "메일": "전자우편",
                "이메일": "전자우편", "메시지": "문자"}


def request_method(text: str) -> str | None:
    """신청 방법. 매체(서면·전화·문자…)를 먼저 찾고, 없을 때만 방식(직접·방문)을 쓴다('직접 신청서 서면으로 내고' → 서면)."""
    t = text or ""
    # 뺀 매체('서면이 아니라 전화로', '문자 말고 전화로')는 건너뛴다(2026-12-07 감사)
    m = next((x for rx in (_MEDIUM, _MANNER) for x in rx.finditer(t) if not rejected_after(t, x.end())), None)
    return _METHOD_WORD.get(m.group(0), re.sub(r"\s+", "", m.group(0))) if m else None


# ---------- 형사처벌·변상 ----------
CRIME = re.compile(r"형사|처벌|변상|벌금|수사|입건|기소|송치|공탁|반환|합의금|배상|재판|구속|고소|고발|징역|선고|군사경찰|군검찰|검찰|경찰|법원")
# 형사·변상이 '없다'는 끝맺음. '처벌을 원하지 않는다'처럼 다른 서술의 부정은 넣지 않는다
_CRIME_NONE = re.compile(r"(?:없(?:는|다는|을)\s*(?:것|거|걸|듯)\S*(?:\s*\S+){0,2}|없\S{0,6}|아님\S{0,3}|아닙니다|안\s*(?:됐|됨|되었|했|함|받았|받음)\S{0,5}|"
                         r"(?:진행|입건|기소|처벌|변상|수사|송치)\S{0,3}\s*(?:되지|하지|받지)\s*않\S{1,6}|(?<![A-Za-z])[Xx]|무관\S{0,4}|ㄴㄴ)" + _END)
# 형사 절차가 진행 중이라는 말('경찰에서 조사 중입니다', '군검찰에서 수사하고 있어요')은 아직 모른다는 말이 아니라 진행 내용이다
_PROCESS = re.compile(r"(?:수사|조사|재판|공판|심리|기소|송치)\s*(?:중|진행|하고\s*있|받고\s*있|되고\s*있)")


def crime_status(text: str, type_word: re.Pattern) -> tuple[str | None, str, bool]:
    """→ (형사·변상 상태, 비위 유형을 말한 부분, 유형을 모른다고 했는가).
    상태: None(말하지 않음) / '없음' / '<unknown>' / 진행 내용(형사·변상을 말한 마디들).
    형사·변상 낱말이 나온 마디만 본다. 그 마디 앞머리에 유형 낱말이 있으면 앞머리는 유형 부분이다('직무태만 해당, 형사처벌 없음')."""
    bodies: list[tuple[str, str]] = []
    type_parts: list[str] = []
    type_unknown = False
    for sent in SH.sentences(SH.norm(text or "")):
        for cl in SH.clauses(sent, commas=True):
            m = CRIME.search(cl)
            if not m:
                type_parts.append(cl)
                type_unknown = type_unknown or SH.undecided(cl)
                continue
            body = cl
            if type_word.search(cl[: m.start()]):
                type_parts.append(cl[: m.start()])
                body = cl[m.start():]
            kind = ("unknown" if SH.undecided(body) and not _PROCESS.search(body)
                    else "none" if _CRIME_NONE.search(body) else "said")
            bodies.append((kind, body.strip()))
    kinds = {k for k, _ in bodies}
    if "said" in kinds:
        status = " ".join(b for _k, b in bodies).strip(" ,")
    elif "unknown" in kinds:
        status = "<unknown>"
    elif "none" in kinds:
        status = "없음"
    else:
        status = None
    return status, " ".join(type_parts), type_unknown


# ---------- 집행 여건 ----------
_TOPIC_ONLY = re.compile(r"^(?:[가-힣]+\s*){1,3}(?:은|는|도|부터|먼저)?(?:요)?[\s.!~,]*$")
# 제외하는 말('휴가 가는 거 말고는 없어요', '입원 중이라 어렵고 그 외엔 없습니다'): 앞에 말한 것이 사정이다
_EXCEPT = re.compile(r"[가-힣A-Za-z0-9]\s*(?:말고(?:는|도|엔)?|(?:이)?외(?:에는|엔|에|에도)|빼고(?:는|도)?|빼면|제외하(?:고(?:는|도)?|면))(?=\s|$)")


def excepts(text: str) -> bool:
    """제외하는 말 앞에 제외한 것을 말했는가('휴가 가는 거 말고는' — 예; '그 외에는 없어요'처럼 가리키는 말뿐이면 아니오)."""
    for c in (c for s in SH.sentences(SH.norm(text or "")) for c in SH.clauses(s)):
        m = _EXCEPT.search(c)
        if m and _DEICTIC.sub(" ", c[: m.start() + 1]).strip():
            return True
    return False


def execution_clear(text: str) -> bool:
    """집행에 지장이 될 사정이 없다는 답인가: 사정을 말한 마디가 없고 모든 마디가 '없다'로 끝난다.
    '○○ 말고는(외에는) 없다'는 ○○이 사정이다(2026-12-07 감사)."""
    cls = [c for s in SH.sentences(SH.norm(text or "")) for c in SH.clauses(s)]
    cls = [c for c in cls if not (_TOPIC_ONLY.match(c) and not neg(c))]
    if excepts(text):
        return False
    return bool(cls) and all(neg_end(c) for c in cls)
