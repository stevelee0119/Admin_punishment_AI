"""단계별 유의사항(조언) 카탈로그 (사용자 지침: 챗봇이 절차별 유의사항을 조언).

- 문구는 법령·훈령 조문을 쉽게 옮긴 것이며 반드시 근거 조문 ID를 붙인다. 근거 없는 조언을 만들지 않는다.
- 근거 자료는 '법무 검토 전 원문'이다. 조언은 판단이 아니라 확인할 점을 알려 주는 것이다.
- when(case): 사건 정보에 따라 보여 줄지 결정(예: 수사 개시 통보를 입력했을 때). guide_item: 관련 질문.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Callable

from ..domain.util import known


def _cf(c, k):
    return known(c["case_fields"].get(k))


def _final_kind(c) -> str | None:
    """7단계 조건의 기준 처분: 최종 조치(감경 뒤)가 있으면 그것, 없으면 의결 결과."""
    return _cf(c, "final_disposition") or _cf(c, "decision_disposition")


def _refused(c) -> bool:
    """5단계 답에서 수령 거부를 말했을 때(교부 상태 답이나 '특별한 사정' 답)."""
    return "거부" in (_cf(c, "notice_special") or "")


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
    if str(_cf(c, "disposition_date") or _POWER_FROM)[:10] < _POWER_FROM:
        return False
    return _power_words(c) or "abuse_of_power" in (_cf(c, "violation_types") or [])


def victim_power_check(c) -> bool:
    """영내 폭행·가혹행위의 상대가 아랫사람이라, 지위·관계의 우위를 이용한 행위인지 담당자가 확인해야 하는 사건인가."""
    words = _act_words(c)
    return not victim_rights(c)["result"] and bool(_VIOLENCE_WORDS.search(words) and _BELOW.search(words))


def victim_rights(c) -> dict:
    """{'result': 결과 통보 요청권 안내 대상, 'schedule': 개최일시 안내·진술권 대상}."""
    words = _act_words(c)
    sexual = bool(_RESULT_WORDS.search(words)) or "sexual_violence" in (_cf(c, "violation_types") or [])
    return {"result": sexual or _power(c), "schedule": sexual or bool(_SCHEDULE_WORDS.search(words))}


def _victim_rights_text(c) -> str:
    r = victim_rights(c)
    parts = []
    if r["result"]:
        parts.append("성폭력·성희롱이나 지위·관계의 우위를 이용한 행위(갑질·직장 내 괴롭힘 등) 사건이면 피해자는 징계처분등의 결과를 통보해 달라고 "
                     "요청할 수 있고, 징계권자는 이 사실을 피해자에게 안내해야 합니다(군인사법 제59조제8항 각 호, 군인 징계령 "
                     "제22조의3제1항·제2항). 지위·관계의 우위를 이용한 행위는 피해자가 개인인 경우이며 2026. 12. 10. 이후의 처분부터 해당합니다.")
    elif victim_power_check(c):
        parts.append("상대가 후임·부하이므로 지위나 관계의 우위를 이용한 행위인지 확인해 주세요. 해당하면 피해자에게 징계처분등의 결과 통보를 "
                     "요청할 수 있다는 사실을 안내해야 합니다(군인사법 제59조제8항제3호, 군인 징계령 제22조의3제1항·제2항).")
    if r["schedule"]:
        parts.append("성폭력·성희롱·영내 폭행·가혹행위 사건(훈령 제2장 주요사건)의 피해자는 신청하면 징계위원회 개최일 3일 전에 개최일시를 "
                     "안내받아 징계위원회에 출석해 진술할 수 있습니다(훈령 제27조, 부득이하면 기간 단축 가능).")
    return " ".join(parts) + " 안내 문서는 육군규정 서식이며, 우측 문서 목록의 ‘피해자 권리 안내서’ 자리에서 확인할 수 있습니다."


@dataclass(frozen=True)
class Advice:
    id: str
    step: int
    title: str
    text: "str | Callable[[dict], str]"
    source_ids: tuple[str, ...]
    guide_item: str | None = None
    level: str = "info"  # info | caution
    when: Callable[[dict], bool] = lambda c: True


ADVICE: list[Advice] = [
    # S01
    Advice("a01_jurisdiction", 1, "관할 확인",
           "징계사건은 징계혐의자의 소속부대에서 처리하는 것이 원칙이며, 상급부대의 장이 명한 경우 등에는 상급부대에서 처리합니다.",
           ("ADM_3084:제16조",), "s01_subject"),
    Advice("a01_limitation", 1, "징계시효",
           "징계의결등의 요구는 징계 사유가 발생한 날부터 정해진 기간(사유에 따라 10년·5년·3년)이 지나면 할 수 없습니다. 행위별 일자를 정확히 입력해 주세요. ‘다음 단계 확인사항’에서 행위별 시효 마지막 날을 계산해 보여 줍니다. 요구한 날은 징계권자가 징계사실조사결과보고서에 ‘징계의결요구’로 결재한 날입니다.",
           ("ADM_3084:제22조", "LAW_MPA:제60조의3"), "s01_acts", "caution"),
    # 행위 질문과 함께(2026-12-06 사용자 결정: 삭제된 목격자 질문에 묶여 한 번도 나오지 않던 안내를 1단계로 옮김)
    Advice("a01_privacy", 1, "관련자 개인정보",
           "혐의사실에는 피해자를 ‘피해자 A(후임 일병)’처럼 적어요. 연락처·주민등록번호는 입력하지 마세요. 자동으로 걸러 주지 않으므로 직접 확인해 주세요.",
           (), "s01_privacy"),
    # 질문에 답하는 것만으로 혐의사실 초안을 완성해야 한다고 오해하지 않게(2026-12-12 사용자 요청)
    Advice("a01_draft_help", 1, "징계혐의사실 초안 만들기",
           "질문에 답하면 우측에 징계혐의사실 문장이 바로 만들어져요. 질문에만 기대어 완성하지 않아도 돼요. "
           "1단계 마지막에는 AI가 문장을 한 번 더 정리해요(바뀐 곳은 노란색으로 잠깐 표시). "
           "일시가 잘못 들어갔거나 표현이 어색하면 ‘첫 번째 일 혐의사실을 ‘…’로 바꿔 줘’처럼 말로 고치거나, "
           "우측 문서의 ‘한글에서 수정’으로 열어 고친 뒤 저장(Ctrl+S)하세요. 저장한 내용은 우측 초안과 이후 단계 문서에 반영돼요.",
           (), "s01_privacy"),
    Advice("a01_audit", 1, "감사원 조사 중인 사건",
           "감사원에서 조사 중인 사건은 조사 개시 통보를 받은 날부터 징계의결등의 요구나 그 밖의 징계 절차를 진행하지 못합니다.",
           ("LAW_MPA:제59조의3", "ADM_3084:제23조"), "s01_notice", "caution", lambda c: _cf(c, "notice_kind") == "감사원"),
    Advice("a01_investigation", 1, "수사 개시 통보를 받은 경우",
           "수사 개시 통보를 받은 징계권자는 징계 절차를 진행할지 지체 없이 결정해야 합니다. 진행하지 않기로 결정하면 징계등 혐의자에게 별지 제5호의2서식으로 서면 통보해야 하고, 절차를 중지한 경우 별지 제5호서식 징계절차 중지결정서를 기록에 첨부합니다.",
           ("DEC_MDD:제8조", "ADM_3084:제23조"), "s01_notice", "caution", lambda c: _cf(c, "notice_kind") == "수사기관"),
    # S02
    Advice("a02_victim_rights", 2, "피해자 권리 안내 대상 사건", _victim_rights_text,
           ("DEC_MDD:제22조의3", "LAW_MPA:제59조", "ADM_3084:제27조", "ADM_3084:제9조", "ADM_3084:제10조"), "*", "caution",
           lambda c: any(victim_rights(c).values())),
    Advice("a02_double", 2, "이중징계 금지",
           "같은 비행 사실에 대해 두 번 징계하거나 두 종류 이상의 징계처분을 함께 할 수 없습니다. 같은 행위로 이미 처분받은 사실이 있는지 확인해 주세요.",
           ("DEC_MDD:제3조",), "s02_narrative"),
    Advice("a02_surcharge", 2, "징계부가금 대상 행위",
           "금품·향응 수수, 공금 횡령 등 법에 정한 행위가 징계 사유이면 징계와 별도로 징계부가금 부과 의결을 요구해야 합니다. 프로그램은 혐의사실·징계건명에 금품·향응·공금 같은 낱말이 있는지만 보고 ‘해당됨/해당 없음’을 넣어 두며, 법적 해당 여부는 판단하지 않으니 확인해 주세요.",
           ("LAW_MPA:제56조의2",), "s02_narrative"),
    # S03
    Advice("a03_investigate", 3, "조사와 소환",
           "징계권자는 비행사실이 징계사유에 해당하는지 조사해야 하며, 징계업무담당자에게 조사를 명할 수 있습니다. 징계업무담당자는 조사를 위해 징계혐의자와 참고인을 소환할 수 있습니다.",
           ("ADM_3084:제20조",), "s03_materials"),
    Advice("a03_time", 3, "조사 시간과 휴식",
           "실제 조사시간은 8시간, 대기·휴식·식사 등을 합한 조사시간은 12시간을 넘지 않아야 하고, 특별한 사정이 없으면 2시간마다 10분 이상 휴식을 주어야 합니다. 피해자·참고인 조사에도 준용합니다.",
           ("ADM_3084:제20조의2",), "s03_materials", "caution"),
    Advice("a03_victim", 3, "피해자 진술권",
           "주요사건에서 피해자가 신청하면 징계위원회는 개최일 3일 전에 피해자에게 개최일시를 안내해야 합니다(부득이한 경우 단축 가능). 피해자 의사를 미리 확인해 두면 5단계에서 다시 묻지 않습니다.",
           ("ADM_3084:제27조",), "s03_prefs", "info", lambda c: any((p["fields"].get("relation") or {}).get("value") == "피해자" for p in c["parties"])),
    # S04
    Advice("a04_report", 4, "징계혐의 사실조사결과 보고",
           "조사가 끝나면 징계업무담당자는 별지 제1호서식 ‘징계혐의 사실조사결과 보고’를 작성해 징계권자에게 징계위원회 의결 요구 여부를 건의합니다. 의결 불요구를 건의할 때에는 그 보고에 이유를 적어야 합니다.",
           ("ADM_3084:제20조",), "s04_decision", "caution"),  # 조사 의견 질문 삭제(2026-12-05) 뒤 건의 질문과 함께
    Advice("a04_not_required", 4, "의결 불요구와 경고",
           "징계권자는 건의를 받고 징계 필요성이 없다고 인정하면 의결을 요구하지 않을 수 있습니다. 이 경우 별지 제4호서식 경고장을 수여할 수 있으며, 수여하려면 행정절차법에 따라 사전 통지와 의견제출 기회를 주어야 합니다.",
           ("ADM_3084:제21조",), "s04_decision", "caution", lambda c: _cf(c, "referral_decision") == "not_required"),
    Advice("a04_request", 4, "의결 요구 시 준비 서류",
           "징계위원회에 징계의결등을 요구할 때에는 별지 제2호서식 확인서를 관할 징계위원회에 내고, 별지 제6호서식 징계의결등 요구 고지서 사본을 심의대상자에게 보냅니다(5단계에서 준비).",
           ("ADM_3084:제20조",), "s04_decision", "info", lambda c: _requested(c)),
    # 징계의결불요구(서면경고) 경로(2026-12-13 사용자 요청). 이 경로에서는 5~9단계 위원회 유의사항 대신 이것만 보인다(for_step).
    Advice("w05_reason", 5, "징계의결불요구 사유서",
           "위원회를 열지 않으므로 5·6단계 대신 불요구 사유서와 처분사전통지서를 작성합니다. 불요구 사유서는 육군규정 서식을 받은 뒤 반영하며, "
           "지금은 4단계에서 말한 불요구 사유와 혐의사실을 참고로 보여 줍니다.",
           ("ADM_3084:제21조",), "w05_prenotice", "info", lambda c: _warn(c)),
    Advice("w05_prenotice", 5, "처분사전통지와 의견제출 기회",
           "경고장을 수여하려면 행정절차법 제21조·제27조에 따라 징계혐의자에게 미리 처분의 제목, 원인이 되는 사실과 처분 내용·법적 근거, 의견을 제출할 수 있다는 뜻과 "
           "내지 않을 때의 처리방법, 제출처와 기한을 알려야 합니다(훈령 제21조제4항, 처분사전통지서 = 행정절차법 시행규칙 별지 제8호서식). "
           "제출기한은 의견제출에 필요한 기간을 10일 이상으로 고려해 정합니다.",
           ("ADM_3084:제21조", "LAW_APA:제21조", "LAW_APA:제27조"), "w05_prenotice", "caution", lambda c: _warn(c)),
    Advice("w07_withdraw", 7, "제출 의견의 반영과 서면경고 철회",
           "징계혐의자가 낸 의견이 상당한 이유가 있다고 인정되면 처분에 반영해야 합니다(행정절차법 제27조의2제1항). 경고장 수여는 징계권자가 ‘할 수 있는’ 조치이므로 "
           "(훈령 제21조제3항), 의견을 받아들여 서면경고를 하지 않기로 하면 ① 징계권자가 철회를 결정하고 ② 결정일과 고려한 의견 요지를 기록한 뒤 "
           "③ 징계혐의자에게 서면경고를 하지 않는다고 알리고 ④ 경고장 없이 10단계 결과 정리(징계사건기록·결과보고)로 갑니다. 의견을 반영하지 않고 경고장을 준 경우, 당사자가 처분이 있음을 안 날부터 "
           "90일 안에 요청하면 그 이유를 서면으로 알려야 합니다(같은 조 제2항). 기한까지 의견을 내지 않으면 의견이 없는 것으로 봅니다(행정절차법 제27조제4항).",
           ("LAW_APA:제27조의2", "LAW_APA:제27조", "ADM_3084:제21조"), "w07_opinion", "caution", lambda c: _warn(c)),
    Advice("w08_warning", 8, "경고장 수여",
           "징계권자는 별지 제4호서식 경고장을 수여합니다. 일련번호는 징계권자의 경고장 수여일자 순서로 매기고 새 연도마다 다시 시작합니다(훈령 제21조제3항, 서식 작성요령 ①). "
           "④란은 혐의사실을 적고 ‘엄중 문책하여야 할 것이나’로 끝내며, ⑥란에 경고에 그치는 참작사항을 적습니다.",
           ("ADM_3084:제21조",), "w08_warning", "info", lambda c: _warn(c)),
    # 2단계에서는 드러나지 않고 4단계 비위 유형('갑질')으로 처음 해당하게 된 사건
    Advice("a04_victim_rights", 4, "피해자 권리 안내 대상 사건", _victim_rights_text, ("DEC_MDD:제22조의3", "LAW_MPA:제59조"), "*", "caution",
           lambda c: victim_rights(c)["result"] and not (_RESULT_WORDS.search(_act_words(c)) or _power_words(c))),
    # S05 — 조문 문구를 옮긴 것이며 기간 계산은 하지 않는다(법무 검토 전).
    Advice("a05_attend", 5, "출석통지서 도달 시점",
           "징계위원회가 심의 일시 등을 고지할 때에는 출석통지서를 교부하되, 개최일 3일 전에 심의대상자에게 도달되도록 해야 합니다. 부득이한 경우에는 그 기간을 단축할 수 있습니다. 실제 받은 일시를 기록해 두세요.",
           ("DEC_MDD:제9조",), "s05_delivery", "caution"),
    Advice("a05_waiver", 5, "출석 진술 포기·서면심사",
           "심의대상자가 출석 진술을 원하지 않으면 출석 진술 포기서를 받아 기록에 첨부하고 서면심사로 의결할 수 있습니다. 포기서 없이 정당한 이유 없이 출석하지 않으면 그 사실을 기록에 남기고 서면심사로 의결할 수 있습니다.",
           ("DEC_MDD:제9조",), "s05_delivery"),
    Advice("a05_refuse", 5, "출석통지서 수령 거부",
           "심의대상자가 출석통지서 수령을 거부하면 징계위원회에서의 진술권을 포기한 것으로 봅니다. 다만 수령을 거부한 경우에도 위원회에 출석해 진술할 수 있습니다. "
           "소속 부대(기관)의 장을 거쳐 교부했는데 거부했다면, 교부상황을 위원회에 통보할 때 수령 거부 사실을 증명하는 서류를 첨부해야 합니다.",
           ("DEC_MDD:제9조",), "s05_delivery", "caution", lambda c: _refused(c)),
    Advice("a05_victim", 5, "피해자 개최일시 안내",
           lambda c: _victim_request_text(c),
           ("ADM_3084:제27조",), "s05_hearing", "info",
           lambda c: any((p["fields"].get("schedule_notice") or {}).get("value") == "yes" for p in c["parties"])),
    # S06
    Advice("a06_compose", 5, "징계위원회 구성",
           "징계위원회는 위원장 1명을 포함해 3명 이상 7명 이하의 위원으로 구성합니다. 위원은 장교(심의대상자가 부사관이나 병이면 장교 및 그보다 선임인 부사관) 중에서 징계권자가 임명하고, "
           "위원장은 위원 중 최상위 서열자입니다. 인원·자격 충족 여부는 프로그램이 판단하지 않습니다.",
           ("DEC_MDD:제5조",), "s06_members", "caution"),
    Advice("a06_gender", 5, "성범죄·성희롱 사건의 위원 성별",
           "성폭력범죄나 성희롱 사건을 심의하는 징계위원회는 피해자와 같은 성별의 위원이 3분의 1 이상 포함되어야 합니다. 부득이하게 그렇게 구성할 수 없으면 정해진 승인권자의 사전 승인을 받아야 합니다.",
           ("DEC_MDD:제5조",), "s06_gender", "caution", lambda c: _sexual_case(c)),
    Advice("a06_quorum", 6, "의결 정족수와 부사관 위원",
           "징계위원회는 위원장을 포함한 위원 과반수의 출석과 출석위원 과반수의 찬성으로 의결하며, 4명 이하로 구성된 경우 3명 이상이 출석해야 합니다. 심의대상자가 병이면 부사관인 위원 1명 이상이 출석해 심의·의결에 참여해야 합니다.",
           ("DEC_MDD:제14조",), "s06_vote", "caution"),
    Advice("a06_vote", 6, "의견이 나뉠 때의 의결 방법",
           "어떤 하나의 의견이 출석위원 과반수에 이르지 못하면, 과반수에 이를 때까지 심의대상자에게 가장 불리한 의견에 차례로 유리한 의견을 더해 그중 가장 유리한 의견을 합의된 의견으로 봅니다. 의결은 무기명 투표로 합니다.",
           ("DEC_MDD:제14조",), "s06_vote", "caution"),
    Advice("a06_send", 6, "의결서 송부",
           "의결을 했으면 지체 없이 의결서에 징계등의 원인이 된 사실, 증거의 판단, 관계 법령 등을 구체적으로 밝혀 징계권자에게 송부해야 합니다.",
           ("DEC_MDD:제17조",), "s06_record"),
    # S07
    Advice("a07_deadline", 7, "징계권자의 처분 기한",
           "징계권자는 의결서를 송부받은 날부터 15일 이내에 징계처분등을 해야 합니다. 의결서를 받은 날을 기록해 두세요.",
           ("DEC_MDD:제19조",), "s07_final", "caution"),
    Advice("a07_legality", 7, "적법성심사",
           "징계위원회가 군기교육을 의결하면, 징계권자는 조치 전에 국방부 군인권지키미 사이트에서 인권담당 군법무관에게 적법성심사를 요청합니다"
           "(요청 절차는 군인권지키미에서 진행되며 이 프로그램은 요청서를 만들지 않습니다). 군법무관의 적법성심사 의견을 회신받은 뒤 그 의견을 존중해 "
           "확인·감경·유예 등 조치를 합니다. 징계사유에 해당하지 않는다는 의견이면 군기교육처분을 할 수 없고, 절차에 중대한 흠이 있다는 의견이면 "
           "다시 징계위원회에 회부할 수 있습니다. 의견과 달리 처분하려면 의결서에 그 사유를 밝혀 사본을 군법무관에게 송부해야 합니다. "
           "이 프로그램은 요청일과 회신 내용만 기록합니다.",
           ("DEC_MDD:제18조", "LAW_MPA:제59조의2", "ADM_3084:제42조"), "s07_legality", "info", lambda c: _final_kind(c) == "군기교육"),
    Advice("a07_approval", 7, "강등 승인",
           "징계권자가 강등처분을 하려면 승인을 받아야 합니다. 병의 강등은 연대장, 함정장 및 전대장의 승인을 받습니다. 다만, 징계권자가 임용권자보다 상급자인 경우에는 그러하지 아니합니다.",
           ("LAW_MPA:제58조",), "s07_approval", "caution", lambda c: _final_kind(c) == "강등"),
    Advice("a07_reduce", 7, "징계 감경 및 유예",
           "징계권자는 공적 등 정해진 사유가 있으면 의결된 징계의 종류에서 한 단계 감경할 수 있고, 장교·준사관·부사관의 근신·견책 의결은 "
           "같은 사유가 있고 뉘우치는 등의 사정이 현저하면 집행을 6개월 유예할 수 있습니다. 이미 감경했거나 감경할 수 없는 징계사유이면 유예할 수 없습니다. "
           "감경·유예 사유는 직접 입력하며 앱이 자동으로 채우지 않습니다.",
           ("DEC_MDD:제20조", "DEC_MDD:제21조"), "s07_final"),  # 훈령 제45·46조는 같은 내용이라 빼고 징계령만(2026-12-06 사용자 요청)
    # S08
    Advice("a08_deliver", 8, "처분서 교부",
           "징계권자가 징계처분을 결정하면 지체 없이 본인에게 징계처분서를 교부해야 합니다. 교부불능이면 사유를 기록하되, 기록만으로 도달된 것으로 보지 않습니다.",
           ("DEC_MDD:제22조",), "s08_delivery", "caution"),
    Advice("a08_appeal", 8, "항고 안내",
           "징계처분을 받은 사람은 처분을 통지받은 날부터 30일 이내에 항고할 수 있습니다. 처분서 서식의 안내 문구를 그대로 둡니다.",
           ("LAW_MPA:제60조",), "s08_delivery"),
    Advice("a08_victim", 8, "피해자 결과 통보",
           "징계처분 사유가 정해진 사유에 해당하면 피해자에게 결과 통보를 요청할 수 있다는 사실을 안내해야 하며, 요청이 있으면 결과 통보서로 알립니다. 통보받은 내용을 공개하면 처벌받을 수 있다는 유의사항이 서식에 있습니다.",
           ("DEC_MDD:제22조의3",), "s08_victim", "info", lambda c: any((p["fields"].get("relation") or {}).get("value") == "피해자" for p in c["parties"])),
    # S09
    Advice("a09_postpone", 9, "집행 연기·중지",
           "징계처분을 받은 사람의 질병, 구속 등으로 집행할 수 없으면 징계권자가 집행을 연기하거나 중지할 수 있습니다. 앱은 실제 입소·종료 등 집행 결과를 추적하지 않습니다.",
           ("DEC_MDD:제23조",), "s09_order"),
    Advice("a09_edu", 9, "군기교육",
           "군기교육은 국방부령으로 정하는 기관에서 교육·훈련하는 것이며 기간은 15일 이내입니다. 여기에 적는 입소 일정은 의뢰할 때 쓰는 ‘예정’ 값입니다(의뢰 공문은 프로그램이 만들지 않습니다).",
           ("LAW_MPA:제57조",), "s09_edu", "info", lambda c: _cf(c, "final_disposition") == "군기교육"),
    # S10
    Advice("a10_scope", 10, "결과보고 범위",
           "결과보고에는 필요한 항목만 넣고 피해자 연락처·위원별 표결은 넣지 않습니다. 앱은 실제 집행·불복 절차가 끝났다고 보증하지 않으며, 종결은 자료를 보관하는 것이고 삭제는 별도 기능입니다.",
           ("LAW_MPA:제60조",), "s10_result"),
]


def _victim_request_text(c: dict) -> str:
    """5단계 개최일시 안내 때 3단계에서 기록한 피해자의 신청(언제·어떻게)을 보여 준다(2026-12-05 사용자 요청)."""
    from ..documents.catalog_b2 import _fmt_date  # noqa: PLC0415
    rows = []
    for p in c["parties"]:
        f = p["fields"]
        if (f.get("relation") or {}).get("value") != "피해자" or (f.get("schedule_notice") or {}).get("value") != "yes":
            continue
        alias = (f.get("alias") or {}).get("value") or "피해자"
        d = _fmt_date((f.get("schedule_request_date") or {}).get("value")) or "신청일 미기록"
        m = (f.get("schedule_request_method") or {}).get("value") or "신청 방법 미기록"
        told = {"yes": "권리 고지함", "no": "권리 고지 안 함"}.get((f.get("rights_notified") or {}).get("value"), "권리 고지 여부 미기록")
        rows.append(f"{alias}: {d} {m}으로 신청({told})")
    from ..documents.catalog_c import hearing_place_text  # noqa: PLC0415
    place = hearing_place_text(c)
    where = f" 안내할 장소: {place}(출석통지서 출석장소와 같음)." if place else ""
    return ("훈령 제27조제1항에 따라 신청한 피해자에게 개최일 3일 전까지 개최일시를 안내해야 합니다(부득이하면 단축 가능). 3단계 기록: "
            + "; ".join(rows) + "." + where + " 피해자 징계 일정 안내서는 육군규정 서식이라 서식을 받은 뒤 반영합니다(지금은 오른쪽에 문서 자리만 있음). 피해자 이름·연락처는 문서에 넣지 않습니다.")


def _requested(c) -> bool:
    from ..domain import route  # noqa: PLC0415
    return route.requested(c)


def _warn(c) -> bool:
    from ..domain import route  # noqa: PLC0415
    return route.warning_path(c)


def for_step(case: dict, step: int) -> list[dict]:
    # 서면경고 경로의 5단계 이후는 위원회 절차 유의사항을 보이지 않는다(그 경로 전용 'w…' 항목만, 2026-12-13)
    warn = step >= 5 and _warn(case)
    return [{"id": a.id, "title": a.title, "text": a.text(case) if callable(a.text) else a.text, "source_ids": list(a.source_ids),
             "guide_item": a.guide_item, "level": a.level}
            for a in ADVICE if a.step == step and a.when(case) and (not warn or a.id.startswith("w"))]
