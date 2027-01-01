"""사건 정보에서 바로 읽는 사실: 칸 값, 기준 처분, 성 관련 사건·피해자 권리 안내 대상(유의사항·대화·문서·절차 안내가 함께 쓴다)."""
from __future__ import annotations

import re

from ..dialogue.duty import MONEY_RECEIPT
from ..domain.casefields import case_value
from ..domain.util import known


_SEXUAL = ("성희롱", "성폭력", "성추행", "성폭행", "강제추행", "성범죄", "불법촬영")


def _sexual_case(c) -> bool:
    if "sexual_violence" in (case_value(c, "violation_types") or []):  # 'harassment' 칸은 성매매도 포함해 쓰지 않는다
        return True
    for a in c.get("acts", []):
        f = a["fields"]
        txt = " ".join(str((f.get(k) or {}).get("value") or "") for k in ("charge_category", "content", "title"))
        if any(w in txt for w in _SEXUAL):
            return True
    return False


# 피해자 권리 안내 대상(2026-12-06 사용자 요청). 판단은 건명·행위 낱말로만 하고, 안내 여부는 담당자가 정한다.
# - 결과 통보 요청권: 징계처분 사유가 징계령 제20조제2항제6호(성폭력범죄)·제8호(성희롱)이면 징계권자가 안내(징계령 제22조의3제2항, 2026. 12. 10. 시행 판)
# - 개최일시 안내·진술권: 훈령 제2장 주요사건 중 피해자가 있는 성 관련(제9조)·영내 폭행·가혹행위(제10조) 사건(훈령 제27조)
_RESULT_WORDS = re.compile(r"성폭력|성희롱|성추행|성폭행|강제추행|성범죄|불법\s*촬영")
# 지위나 관계의 우위를 이용한 행위(2027-01-01 사용자 결정): 군인사법 제59조제8항제3호(2026. 12. 10. 시행) → 징계령 제22조의3제1항 →
# 제20조제2항제13호(「공무원 행동강령」 제13조의3의 부당한 행위, 피해자가 개인일 때)·제19호(직장 내 괴롭힘). 부칙(법률 제21765호) 제2조: 시행 뒤 하는 처분부터.
# 영내 폭행·가혹행위는 대상에 넣지 않는다(사용자 결정): 상대가 아랫사람일 때 우위를 이용한 행위인지 '확인'만 권한다.
_POWER_WORDS = re.compile(r"갑질|직권\s*남용|괴롭[힘히혔]|따돌[림리렸]|부당한\s*지시|(?<![가-힣])강요")
_POWER_FROM = "2026-12-10"
_BELOW = re.compile(r"후임|부하|하급자|후배")
_VIOLENCE_WORDS = re.compile(r"영내\s*폭행|가혹\s*행위")
_SCHEDULE_WORDS = re.compile(_RESULT_WORDS.pattern + r"|영내\s*폭행|가혹\s*행위")


def _words_of(act) -> str:
    f = act["fields"]
    return " ".join(str((f.get(k) or {}).get("value") or "") for k in ("charge_category", "content", "specific", "title", "target"))


def _act_words(c) -> str:
    return " ".join(_words_of(a) for a in c.get("acts", []))


def _power_words(c) -> bool:
    """영내 폭행·가혹행위 건명의 행위는 글에 '강요' 같은 낱말이 있어도 보지 않는다(2027-01-01 사용자 결정: 미포함)."""
    return any(_POWER_WORDS.search(_words_of(a)) for a in c.get("acts", [])
               if not _VIOLENCE_WORDS.search(str((a["fields"].get("charge_category") or {}).get("value") or "")))


def _power(c) -> bool:
    """제59조제8항제3호(지위·관계의 우위를 이용한 행위)로 보이는 사건인가. 시행 전에 한 처분에는 적용되지 않는다."""
    if str(case_value(c, "disposition_date") or _POWER_FROM)[:10] < _POWER_FROM:
        return False
    return _power_words(c) or "abuse_of_power" in (case_value(c, "violation_types") or [])


def victim_power_check(c) -> bool:
    """영내 폭행·가혹행위의 상대가 아랫사람이라, 지위·관계의 우위를 이용한 행위인지 담당자가 확인해야 하는 사건인가."""
    words = _act_words(c)
    return not victim_rights(c)["result"] and bool(_VIOLENCE_WORDS.search(words) and _BELOW.search(words))


def victim_rights(c) -> dict:
    """{'result': 결과 통보 요청권 안내 대상, 'schedule': 개최일시 안내·진술권 대상}."""
    words = _act_words(c)
    sexual = bool(_RESULT_WORDS.search(words)) or "sexual_violence" in (case_value(c, "violation_types") or [])
    return {"result": sexual or _power(c), "schedule": sexual or bool(_SCHEDULE_WORDS.search(words))}


# 징계부가금(군인사법 제56조의2) 관련 낱말: 금전·물품·향응 등 재산상 이익의 취득·제공, 공금 횡령·유용
_SURCHARGE_WORDS = re.compile(r"금품|향응|공금|횡령|유용|뇌물|재산상\s*이익|제56조의2|" + MONEY_RECEIPT)


def surcharge_guess(case: dict) -> tuple[str, str]:
    """징계부가금 대상 여부를 묻지 않고 혐의사실·징계건명에 금품·공금 관련 낱말이 있는지로 정한다(2026-12-05 사용자 결정).
    법적 적용 판단이 아니라 낱말 확인이므로 반영 메시지로 알리고 사용자가 고칠 수 있다. (값, 찾은 낱말)."""
    for a in case["acts"]:
        f = a["fields"]
        for k in ("charge_category", "content", "specific", "title"):
            m = _SURCHARGE_WORDS.search(known(f.get(k)) or "")
            if m:
                return "yes", m.group(0)
    return "no", ""
