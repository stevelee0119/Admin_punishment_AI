"""사건 정보에서 바로 읽는 사실: 칸 값, 기준 처분, 성 관련 사건·피해자 권리 안내 대상(유의사항·대화·문서·절차 안내가 함께 쓴다)."""
from __future__ import annotations

import re

from ..domain.util import known


def _cf(c, k):
    return known(c["case_fields"].get(k))


def _final_kind(c) -> str | None:
    """7단계 조건의 기준 처분: 최종 조치(감경 뒤)가 있으면 그것, 없으면 의결 결과."""
    return _cf(c, "final_disposition") or _cf(c, "decision_disposition")


_SEXUAL = ("성희롱", "성폭력", "성추행", "성폭행", "강제추행", "성범죄", "불법촬영")


def _sexual_case(c) -> bool:
    if "sexual_violence" in (_cf(c, "violation_types") or []):  # 'harassment' 칸은 성매매도 포함해 쓰지 않는다
        return True
    for a in c.get("acts", []):
        f = a["fields"]
        txt = " ".join(str((f.get(k) or {}).get("value") or "") for k in ("charge_category", "content", "title"))
        if any(w in txt for w in _SEXUAL):
            return True
    return False


# 피해자 권리 안내 대상(2026-12-06 사용자 요청). 판단은 건명·행위 낱말로만 하고, 안내 여부는 담당자가 정한다.
# - 결과 통보 요청권: 징계처분 사유가 징계령 제20조제2항제6호(성폭력범죄)·제8호(성희롱)이면 징계권자가 안내(징계령 제22조의3제1항)
# - 개최일시 안내·진술권: 훈령 제2장 주요사건 중 피해자가 있는 성 관련(제9조)·영내 폭행·가혹행위(제10조) 사건(훈령 제27조)
_RESULT_WORDS = re.compile(r"성폭력|성희롱|성추행|성폭행|강제추행|성범죄|불법\s*촬영")
_SCHEDULE_WORDS = re.compile(_RESULT_WORDS.pattern + r"|영내\s*폭행|가혹\s*행위")


def _act_words(c) -> str:
    out = []
    for a in c.get("acts", []):
        f = a["fields"]
        out += [str((f.get(k) or {}).get("value") or "") for k in ("charge_category", "content", "specific", "title")]
    return " ".join(out)


def victim_rights(c) -> dict:
    """{'result': 결과 통보 요청권 안내 대상, 'schedule': 개최일시 안내·진술권 대상}."""
    words = _act_words(c)
    sexual = bool(_RESULT_WORDS.search(words)) or "sexual_violence" in (_cf(c, "violation_types") or [])
    return {"result": sexual, "schedule": sexual or bool(_SCHEDULE_WORDS.search(words))}
