"""제척·기피·회피 읽기와 안내(훈령 제30조, 군인 징계령 제5조)."""
from __future__ import annotations

import re

from .late_members import MEMBER_MIN, _LIST_SPLIT


# ---- 제척 사유 찾기(2026-12-05 사용자 요청: '부소대장이 피해자야' → 조문의 제척 사유에 맞춰 제외 안내) ----
# 훈령 제30조제1항(군인사법 제58조의3제1항) 각 호. 낱말은 사용자가 위원과의 관계를 말할 때 쓰는 표현.
RECUSAL_GROUNDS = (
    (re.compile(r"피해자|가해자|이해\s*관계|당사자"), "제2호", "위원과 직접적인 이해관계가 있는 안건인 경우"),
    # 일상어(친척·인척·조카·처가 등)도 '친족'으로 본다(사용자 요청 2026-12-05). '사돈'은 민법상 친족이 아니어서 넣지 않는다.
    (re.compile(r"친족|친척|친인척|인척|혈족|일가|집안\s*(?:사람|어른|식구)|가족|식구|배우자|아내|남편|부인|아버지|어머니|아빠|엄마|부모|"
                r"형제|자매|남매|형이|동생|누나|언니|오빠|형부|제부|처제|처형|동서|사촌|육촌|팔촌|[2-8이삼사오육칠팔]\s*촌|삼촌|숙부|숙모|당숙|"
                r"이모|고모|외삼촌|조카|할아버지|할머니|외할|손자|손녀|처남|처가|매형|매제|장인|장모|사위|며느리|시아버지|시어머니|시댁|시누"),
     "제1호", "위원 또는 그 배우자나 배우자이었던 사람이 심의대상자 또는 그 대리인과 친족 관계에 있거나 있었던 경우"),
    (re.compile(r"증언|증인|진술서|진술했|진술을\s*했|감정"), "제3호", "위원이 징계대상 사건에 대하여 감정을 하거나 증언 등을 한 경우"),
    (re.compile(r"대리인|변호"), "제4호", "위원이 징계대상 사건에 대하여 대리인으로 관여하고 있거나 관여하였던 경우"),
)
_NEG = re.compile(r"^\S{0,4}\s*(?:아니|아냐|않)")
_SUBJECT = re.compile(r"([가-힣○]{2,12}?(?:장|관|원사|상사|중사|하사))\s*(?:이|가|은|는|의)(?=\s|$)")


def label_unnamed(case, text: str) -> tuple[dict, list[tuple[str, str]]]:
    """위원 수만 받은 사건(직위 없음)에서 제척 사유와 함께 말한 사람('인사과장이 피해자야')을 위원 한 자리에 직위로 적는다.
    '위원장'은 위원장 자리, 그 밖의 직위는 아직 직위가 없는 위원 자리에 순서대로 둔다. 사유 낱말이 없는 문장의 사람은 적지 않는다.
    반환: (직위를 반영한 사건 사본, [(위원 id, 직위)])"""
    ms = case.get("members") or []
    if not ms or any(((m["fields"].get(k) or {}).get("value")) for m in ms for k in ("position", "name")):
        return case, []
    free = [m for m in ms if ((m["fields"].get("role") or {}).get("value")) == "위원"]
    chair = next((m for m in ms if ((m["fields"].get("role") or {}).get("value")) == "위원장"), None)
    got: list[tuple[str, str]] = []
    for clause in _LIST_SPLIT.split(text):
        if not any(pat.search(clause) for pat, _h, _d in RECUSAL_GROUNDS):
            continue
        for sm in _SUBJECT.finditer(clause):
            who = sm.group(1)
            if any(w == who for _i, w in got):
                continue
            if who == "위원장" and chair is not None:
                got.append((chair["id"], "위원장"))
            elif who != "위원장" and free:
                got.append((free.pop(0)["id"], who))
    if not got:
        return case, []
    pos = dict(got)
    case2 = dict(case, members=[dict(m, fields=dict(m["fields"], position={"value": pos[m["id"]], "knowledge_state": "known"}))
                                if m["id"] in pos else m for m in ms])
    return case2, got


def _member_spans(case, clause: str) -> list[tuple[int, int, str]]:
    spans = []
    for mb in case["members"]:
        for key in ("position", "name"):
            w = ((mb["fields"].get(key) or {}).get("value") or "").strip()
            if len(w) >= 2:
                for m in re.finditer(re.escape(w), clause):
                    spans.append((m.start(), m.end(), mb["id"]))
    # '부소대장' 안의 '소대장'처럼 더 긴 이름에 들어 있는 짧은 이름은 버린다
    return [sp for sp in spans if not any(o[0] <= sp[0] and sp[1] <= o[1] and (o[1] - o[0]) > (sp[1] - sp[0]) for o in spans)]


def recusal_reasons(case, text: str) -> dict[str, list[tuple[str, str, str]]]:
    """위원별로 말에서 찾은 제척 사유: {member_id: [(낱말, 호, 호 내용)]}. 위원을 특정하지 못하면 비운다(짐작하지 않음)."""
    out: dict[str, list[tuple[str, str, str]]] = {}
    for clause in _LIST_SPLIT.split(text):
        spans = _member_spans(case, clause)
        if not spans:
            continue
        for pat, ho, desc in RECUSAL_GROUNDS:
            for m in pat.finditer(clause):
                if _NEG.match(clause[m.end():]):  # '피해자가 아니야'
                    continue
                for _s, _e, mid in spans:
                    out.setdefault(mid, [])
                    if (m.group(0), ho, desc) not in out[mid]:
                        out[mid].append((m.group(0), ho, desc))
    return out


RECUSAL_KEY = "이 위원은 해당 안건의 심의·의결에서 빠져야 해요"


def recusal_highlights(note: str) -> list[str]:
    """제척 안내에서 화면에 형광 표시할 핵심(위원별 제척 사유 줄과 '심의·의결에서 빠져야' 문장, 2026-12-05 사용자 요청)."""
    return [x for x in re.findall(r"[^/.:]+: ‘[^’]+’ → 제30조제1항제\d+호\([^)]*\)", note)] + ([RECUSAL_KEY] if RECUSAL_KEY in note else [])


_EXCLUDED = ("제척", "기피", "회피")


def recusal_shortfall(case) -> str | None:
    """제척·기피·회피로 빠지는 위원을 뺀 인원이 군인 징계령 제5조제1항(위원장 1명을 포함하여 3명 이상)에 못 미치면
    위원 추가 임명을 안내한다(2026-12-05 사용자 요청). 위원장이 빠지면 제5조제2항(위원 중 최상위 서열자)도 알린다.
    요건 충족 여부를 자동 판정하지 않고 안내만 한다."""
    ms = case.get("members") or []
    out = [m for m in ms if ((m["fields"].get("recusal") or {}).get("value")) in _EXCLUDED]
    if not out:
        return None
    left = len(ms) - len(out)
    chair_out = any(((m["fields"].get("role") or {}).get("value")) == "위원장" for m in out)
    parts = []
    if left < MEMBER_MIN:
        parts.append(f"제척·기피·회피로 빠지는 위원 {len(out)}명을 제외하면 남는 위원은 {left}명이라, 군인 징계령 제5조제1항"
                     f"(위원장 1명을 포함하여 3명 이상 7명 이하)에 못 미쳐요. 징계권자가 위원을 {MEMBER_MIN - left}명 이상 추가로 임명해야 해요"
                     "(제5조제2항). 부대에 위원 자격이 있는 사람이 모자라면 다른 부대 또는 기관에 소속한 장교 및 부사관 중에서 임명할 수 있어요(제5조제4항).")
    if chair_out:
        parts.append("위원장이 빠지므로, 남은 위원 중 최상위 서열자가 위원장이 돼요(제5조제2항).")
    if not parts:
        return None
    return " ".join(parts) + " 추가 임명한 뒤 위원 수가 바뀌면 ‘위원 수는 4명’처럼 알려 주세요."


def recusal_note(case, hits: dict) -> str:
    rows = []
    for mb in case["members"]:
        if mb["id"] not in hits:
            continue
        f = mb["fields"]
        who = " ".join(x for x in ((f.get("position") or {}).get("value"), (f.get("name") or {}).get("value")) if x) or "해당 위원"
        why = "; ".join(f"‘{w}’ → 제30조제1항{ho}({desc})" for w, ho, desc in hits[mb["id"]])
        rows.append(f"{who}: {why}")
    kin = any(ho == "제1호" for v in hits.values() for _w, ho, _d in v)
    return ("말씀하신 내용을 위원 제척 조문에 맞춰 보면 다음 위원은 제척 사유에 해당해요. "
            + " / ".join(rows)
            + (". ‘친족’은 민법 제777조의 친족(8촌 이내의 혈족, 4촌 이내의 인척, 배우자)을 말해요. 위원 본인뿐 아니라 위원의 배우자(배우자였던 사람 포함)와"
               " 심의대상자(또는 대리인) 사이의 관계도 해당하고, 지금은 관계가 끝났어도 해당해요. 촌수가 이 범위를 넘으면 제척 사유가 아니니 그때는 고쳐 주세요"
               if kin else "")
            + ". 훈령 제30조제1항(군인사법 제58조의3제1항)에 따라 " + RECUSAL_KEY + ". 위원 구성에서 제외하고"
              " 필요하면 다른 위원으로 바꿔 주세요(위원 수가 모자라지 않은지도 확인). 제척으로 적었어요. 해당하지 않으면 ‘제척 아니야’라고 고쳐 주세요.")
