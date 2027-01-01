"""개조식으로 적은 비위사실('일시: … / 장소: … / 내용: …')을 한 문장으로 잇는다(2027-01-01, 적은 낱말만 쓴다)."""
from __future__ import annotations

import re

from . import late_when, place as P
from .amend_words import _memo_ok, _sq


_MEMO_ITEM = re.compile(r"(?:^|(?<=[\n,;/]))\s*(?:[-*•○◦·]|\d+[.)])?\s*(?P<k>(?:비위|행위|사건|발생)?\s*(?:일시|일자|날짜|장소)|상대방|피해자|대상|"
                        r"(?:비위|행위|혐의|사건)?\s*내용|행위|비위사실|동기|경위|이유|사유)\s*[:：]\s*")
_PERSON = re.compile(r"^(?:피해자|목격자|참고인|관련자)\s?[A-Z갑을병정](?:\s*\([^()]*\))?$")
_BODY_HEAD = re.compile(r"^(?:왼쪽|오른쪽|양쪽|양)?\s*(?:신체|얼굴|머리|이마|뺨|볼|턱|입|코|눈|귀|목|멱살|어깨|가슴|배|복부|등|허리|옆구리|팔|손|손목|엉덩이|허벅지|다리|종아리|무릎|정강이|발)\S{0,2}(?:을|를)(?=\s)")


def _memo_key(k: str) -> str:
    """개조식 항목 이름 → 문장에서의 자리."""
    if k.endswith(("일시", "일자", "날짜")):
        return "when"
    return "place" if k.endswith("장소") else "who" if k in ("상대방", "피해자", "대상") else "why" if k in ("동기", "경위", "이유", "사유") else "what"


def _labelled(text: str, found: list[re.Match]) -> dict[str, str] | None:
    """'일시: … / 장소: … / 내용: …'. 같은 항목이 두 번 나오면(일이 여럿) None."""
    got: dict[str, str] = {}
    for m, nx in zip(found, [*found[1:], None]):
        key = _memo_key(_sq(m.group("k")))
        if key in got:
            return None
        got[key] = text[m.end(): nx.start() if nx else len(text)].strip().strip(",;/").strip()
    return got


def _listed(text: str) -> dict[str, str] | None:
    """이름표 없이 '일시, 장소, 상대방, 행위' 순으로 적은 것. 첫 조각이 날짜이고 가운데 조각의 자리를 모두 가릴 수 있을 때만."""
    seg = [x.strip() for x in re.split(r",\s*|\n+", text.strip().rstrip(".")) if x.strip()]
    if not 3 <= len(seg) <= 5 or not late_when.dt_parts(seg[0])["md"] or late_when._without_dt(seg[0]):
        return None
    got = {"when": seg[0], "what": seg[-1]}
    for x in seg[1:-1]:
        if any(late_when.dt_parts(x).values()) and not late_when._without_dt(x):
            got["when"] += " " + x
            continue
        key = "who" if _PERSON.match(x) else "place"
        if key in got or (key == "place" and (P.why_not("hearing_place", x) or not _memo_ok(x))):
            return None
        got[key] = x
    return got if "who" in got or "place" in got else None


def prose(text: str) -> str | None:
    """개조식으로 적은 비위사실을 한 문장으로 잇는다(적은 낱말만 쓴다).
    행위 내용이 없거나 어느 부분인지 가릴 수 없으면 None(예전처럼 말 그대로 읽는다)."""
    text = text or ""
    found = list(_MEMO_ITEM.finditer(text))
    got = _labelled(text, found) if len(found) >= 2 and not text[: found[0].start()].strip() else _listed(text)
    if not got or not got.get("what"):
        return None
    who = got.get("who", "")
    if who and _sq(who.split("(")[0]) not in _sq(got["what"]):
        who += "의" if _BODY_HEAD.match(got["what"]) else "에게"
    else:
        who = ""
    place = got.get("place", "")
    out = " ".join(x for x in (got.get("when", "").rstrip(","), place + ("" if not place or place.endswith("에서") else "에서"), who, got["what"]) if x)
    why = re.sub(r"(?:이유|때문)(?:입니다|임|이었\S*|였\S*)?$", "", got.get("why", "").rstrip(". ")).strip()
    return out + (f". 이유: {why}" if why else "")
