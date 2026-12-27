"""5단계(의결요구·통지): 위원회·일시·전달·위원 구성. 서면경고 경로는 사전통지."""
from __future__ import annotations

from .spec import QuestionSpec as Q

SPECS = (
    Q("committee", steps=(5,), guide="s05_hearing"),
    Q("referral_date", steps=(5,), date_only="referral_date"),
    Q("hearing", steps=(5,), guide="s05_hearing"),
    Q("directions", steps=(5,)),
    Q("notice_delivery", steps=(5,), guide="s05_delivery"),
    Q("attend_delivery", steps=(5,), guide="s05_delivery", prior_example=("notice_received_at", "{}에 직접 줬어요")),
    Q("notice_special", steps=(5,), guide="s05_delivery", why_from="s05_special"),
    Q("victim_notice", steps=(5,)),
    Q("members", steps=(5,), guide="s06_members"),
    Q("gender", steps=(5,), guide="s06_gender"),
    Q("recusal", steps=(5,)),
    Q("prenotice_date", steps=(5,), advice="w05_prenotice"),
    Q("opinion_deadline", steps=(5,)),
    Q("opinion_office", steps=(5,)),
)
