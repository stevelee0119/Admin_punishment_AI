"""5~6단계 위원: 위원 수·명단·성별과 기권."""
from __future__ import annotations

import re

from ..domain import ranks as _ranks
from ..domain.util import known
from ..services.casefacts import _sexual_case
from . import copy as C
from .engine_text import _it


_RANKS = _ranks.ALL
_RANK_ALT = _ranks.BARE
# 계급 바로 뒤를 가리키는 앞보기 묶음('중령과'·'중령(진)과')
_AFTER_RANK = "|".join([f"(?<={r_})" for r_ in _RANKS] + [r"(?<=\(진\))"])
_POSITION_WORD = re.compile(r"장교|장|관|계|사|원|담당|참모|위원|병|반|처|과")
_SURNAMES = set("김이박최정강조윤장임한오서신권황안송전홍유고문양손배백허남심노하곽성차주우구민류나진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예경봉")
_ABSENT = re.compile(r"([가-힣]+(?:\s+(?:" + _RANK_ALT + r"))?)\s*(?:은|는|이|가)?\s*(?:불참|결석|참석\s*못|참석하지\s*않|안\s*왔|오지\s*않)\S*")
_VERBISH = re.compile(r"(?:했|어요|습니다|있|없|이고$|에요$|셋|넷|둘|다섯|\d+\s*명)")
_LIST_SPLIT = re.compile(r"[,.;]|그리고|이고(?=\s)|이며")                # 나열한 말(위원마다의 제척 사유 등)
_JOIN_SPLIT = re.compile(r"(?<=[고며서])\s+|[,.]\s*|그리고\s*")  # 이어진 말(출석·변호인)


def _looks_like_name(pos: str) -> bool:
    return bool(re.fullmatch(r"[가-힣]{2,4}", pos)) and pos[0] in _SURNAMES and not _POSITION_WORD.search(pos[1:])


# 위원 수(2026-12-05 사용자 요청: 구성 대신 위원 수를 묻고 의결기록 위원 표 줄 수를 맞춘다).
# 범위는 군인 징계령 제5조제1항·훈령 제18조제1항 '위원장 1명을 포함하여 3명 이상 7명 이하'(원문 대조).
MEMBER_MIN, MEMBER_MAX = 3, 7
MEMBER_SOURCES = ["DEC_MDD:제5조", "ADM_3084:제18조"]
_KNUM = {"한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "석": 3, "네": 4, "넷": 4, "다섯": 5, "여섯": 6, "일곱": 7,
         "여덟": 8, "아홉": 9, "열": 10}
_COUNT = re.compile(r"(\d+|" + "|".join(sorted(_KNUM, key=len, reverse=True)) + r")\s*(?:명|분|사람|인(?=(?:이요|요|입니다|이에요|으로|로)?(?:[\s,.!~]|$)))")
_KN = "|".join(sorted(_KNUM, key=len, reverse=True))
# 기권: '나머지 한 명은 기권', '1명 기권', '기권 1표'(2026-12-06 사용자 점검: '한명'을 출석 1명으로 읽던 오류)
_ABSTAIN = re.compile(r"(\d+|" + _KN + r")\s*(?:명|표|분|사람)?\s*(?:은|는|이|가|도)?\s*기권|기권\s*(?:이|은|는|가)?\s*(\d+|" + _KN + r")\s*(?:명|표)?|(나머지|남은)\s*(?:위원|분|사람)?\s*(?:은|는|이|가)?\s*기권")


def _abstain_n(t: str) -> int | None:
    m = _ABSTAIN.search(t)
    if not m:
        return None
    g = m.group(1) or m.group(2)
    if g:
        return int(g) if g.isdigit() else _KNUM[g]
    return -1  # '나머지는 기권': 출석 수와 표 수의 차이


_ABSENT_WORD = re.compile(r"불참|결석|참석\s*(?:못|안|하지\s*않)|안\s*(?:왔|나왔|나와)|오지\s*않|빠졌|빠져")
_BARE_COUNT = re.compile(r"\s*(\d)\s*(?:이요|요)?[\s.!~]*")
_WHOLE_BEFORE = re.compile(r"(?:총|모두|합계|합쳐서?|전체|전부|포함\S*)\s*$")
_PART_LABEL = re.compile(r"(?:위원장|위원|" + _RANK_ALT + r")\s*(?:은|는|이|가)?\s*$")
# 위원 수를 다시 말한 꼴(2026-12-07 사용자 점검: 5명으로 적힌 뒤 3명이라고 고쳐 말해도 5명 그대로):
# '위원 수는 3명', '위원을 3명으로 바꿔 줘', '위원은 3명이야', '위원장 포함 3명으로 고쳐 주세요'. 인원 뒤에 다른 서술이 이어지는 말
# ('위원 2명은 여성', '위원 1명이 피해자의 친척')은 위원 수를 말한 것이 아니다.
_RESIZE = re.compile(r"위원(?:장\s*포함\S*)?\s*(?:수|인원)?\s*(?:은|는|을|를|이|가|도)?\s*(?:위원장\s*(?:을|를)?\s*포함\S*\s*)?(?:총|모두|전체)?\s*" + _COUNT.pattern
                     + r"\s*(?:으로|로)?\s*(?:이에요|예요|이야|입니다|이다|임|이요|요|(?:바꿔|고쳐|고칠|수정|정정|변경|줄여|늘려|해)[가-힣]*(?:\s*(?:줘|주세요|줄래요?))?)?[\s.!~]*$")
_RESIZE_OLD = re.compile(r"위원\s*(?:수|인원)\S*\s*" + _COUNT.pattern)


def resize_count(text: str) -> int | None:
    """위원 수를 다시 말한 말이면 그 수."""
    m = _RESIZE.search(text or "") or _RESIZE_OLD.search(text or "")
    if not m or _ABSENT_WORD.search(text):
        return None
    g = m.group(1)
    return int(g) if g.isdigit() else _KNUM[g]


def _plain_member(mb: dict) -> bool:
    """자리만 있는 위원인가(직위·계급·성별·제척 사유처럼 그 사람에 대해 적은 것이 없음). 이런 위원만 수를 줄일 때 뺀다."""
    f = mb["fields"]

    def v(k):
        return known(f.get(k))
    return v("role") == "위원" and not any(v(k) for k in ("position", "rank", "gender")) and v("recusal") in (None, "해당 없음", "확인 필요")


def _members(text: str) -> tuple[list[dict], str | None]:
    """위원 문장 → 사람별 {role, position, rank, attendance}. 문제: 'name'(이름으로 보임), 'unclear'(사람으로 나눌 수 없음)."""
    absents: list[tuple[str, str | None]] = []

    def take(m):
        toks = m.group(1).split()
        pos = re.sub(r"(?:은|는|이|가)$", "", toks[0])
        absents.append((pos, toks[1] if len(toks) > 1 else None))
        return " "
    body = _ABSENT.sub(take, text)
    chair = None
    mc = re.search(r"([가-힣]+(?:\s+(?:" + _RANK_ALT + r"))?)\s*(?:이|가)\s*위원장(?:이고|이며|이에요|입니다|이요)?", body)
    if mc:
        chair = mc.group(1)
        body = body[:mc.start()] + " , " + body[mc.end():]
    body = re.sub(r"\s*(?:이|가)?\s*위원(?!장)(?:들)?(?:이에요|입니다|이고|이며|이요|예요)?(?=[\s,.]|$)", " ", body)
    segs = [chair] if chair else []
    segs += re.split(r"\s*[,，.]\s*|\s*(?:이고|이며|그리고)\s+|\s+및\s+|(?:" + _AFTER_RANK + r")(?:과|와)\s+", body)
    out, role, chair_set = [], "위원", False
    for seg in segs:
        seg = (seg or "").strip(" .")
        if not seg:
            continue
        m = re.match(r"^(위원장|위원)\s*(?:은|는|이|가|으로|로)?\s*", seg)
        if m:
            role = m.group(1)
            seg = seg[m.end():]
        seg = re.sub(r"(?:이에요|예요|이요|요|입니다)$", "", seg).strip()
        seg = re.sub(r"(?:" + _AFTER_RANK + r")(?:이|가)$", "", seg).strip()
        if not seg:
            continue
        if _VERBISH.search(seg):
            return [], "unclear"
        toks = seg.split()
        rank = _ranks.canonical(toks[-1]) if _ranks.is_rank(toks[-1]) and len(toks) >= 2 else None
        pos = " ".join(toks[:-1] if rank else toks)
        if _looks_like_name(pos):
            return [], "name"
        r = "위원장" if (seg == chair or (chair and pos == chair.split()[0])) else role
        if r == "위원장":
            if chair_set:
                r = "위원"
            chair_set = True
        out.append({"role": r, "position": pos, "rank": rank, "attendance": "출석"})
        if role == "위원장":
            role = "위원"
    for pos, rank in absents:  # 불참한 분: 목록에 있으면 불참으로, 없으면 불참 위원으로 더한다
        hit = next((x for x in out if x["position"] == pos), None)
        if hit:
            hit["attendance"] = "불참"
            hit["rank"] = hit["rank"] or rank
        elif not _looks_like_name(pos):
            out.append({"role": "위원", "position": pos, "rank": rank, "attendance": "불참"})
    return out, None


_FEM = r"여성|여자|여군|(?<![가-힣])여(?=$|[\s,.]|이|예|요)"
_MAL = r"남성|남자|남군|(?<![가-힣])남(?=$|[\s,.]|이|예|요)"
_SKIP = re.compile(r"넘어갈|넘어가|생략|건너뛰|안\s*적|적지\s*않|말하지\s*않|안\s*할래|패스")


def _gender_word(t: str) -> str | None:
    """말에 한쪽 성별만 나오면 그 성별."""
    f, m = re.search(_FEM, t), re.search(_MAL, t)
    return None if bool(f) == bool(m) else "여" if f else "남"


def _genders_said(text: str, pos: dict[str, str]) -> dict[str, str]:
    """마디마다 직위로 짚은 위원의 성별. '나머지'·'모두'는 짚지 않은 위원 전체. pos: 위원 id → 직위."""
    got: dict[str, str] = {}
    rest = None
    for cl in re.split(r"\s*[,，.]\s*|(?<=고)\s+|(?<=며)\s+|(?<=고)(?=나머지|그\s*외|다른)", text):
        g = _gender_word(cl)
        if not g:
            continue
        named = [(i, p) for i, p in sorted(pos.items(), key=lambda x: -len(x[1])) if p and p in cl]
        if re.search(r"나머지|그\s*외|다른\s*(?:분|위원)", cl) or (not named and re.search(r"모두|전원|전부|다\s", cl)):
            rest = g
            continue
        for i, p in named:
            if i not in got and not any(p in q and p != q and q in cl for q in pos.values()):  # '과장'이 든 '인사과장'은 인사과장만
                got[i] = g
    if rest:
        for i in pos:
            got.setdefault(i, rest)
    return got


def _genders(case: dict, text: str) -> tuple[list[dict], str | None, bool]:
    """위원 성별(선택): '모두 남성', '인사과장이 여성이고 나머지는 남성', '여성 위원은 없어요'.
    반환 (items, 되물을 질문, 건너뛰기). 이름·직위로 맞추지 못한 인원수만 있는 답은 되묻는다."""
    it = _it
    ms = case["members"]
    if _SKIP.search(text) or not ms:
        return [], None, True
    pos = {m["id"]: ((m["fields"].get("position") or {}).get("value") or "") for m in ms}
    for none, other in ((_FEM, "남"), (_MAL, "여")):  # '여성 위원은 없어요' → 모두 남성
        if re.search(rf"(?:{none})\S*\s*(?:위원\S*\s*)?(?:은|는|이)?\s*(?:없|한\s*명도\s*없)", text):
            return [it(f"/members/{i}/gender", other) for i in pos], None, False
    got = _genders_said(text, pos)
    if not got:
        g = _gender_word(text)
        if not g or re.search(r"\d+\s*명", text) or len(ms) != 1:
            return [], C.ASK["gender_who"], False
        got = {next(iter(pos)): g}
    return [it(f"/members/{i}/gender", g) for i, g in got.items()], None, False


_V_FEM = re.compile(r"여성|여자|여군|여직원|여주무관|여군무원|여하사|여중사|여소위|여중위|여대위")
_V_MAL = re.compile(r"남성|남자|남군|남직원|남주무관")


def victim_gender(case: dict) -> str | None:
    """혐의사실·관련자 기록에 적힌 피해자 성별('같은 과에 근무하는 여성 주무관 피해자 A'). 양쪽이 다 나오거나 없으면 None(짐작하지 않음)."""
    parts = []
    for a in case.get("acts", []):
        f = a["fields"]
        parts += [str((f.get(k) or {}).get("value") or "") for k in ("target", "specific", "content", "title", "act_sentence")]
    for p in case.get("parties", []):
        parts += [str(v.get("value") or "") for v in p["fields"].values() if isinstance(v, dict)]
    t = " ".join(parts)
    fem, mal = bool(_V_FEM.search(t)), bool(_V_MAL.search(t))
    return "여" if fem and not mal else "남" if mal and not fem else None


def gender_composition_note(case: dict) -> tuple[str, bool] | None:
    """성폭력범죄·성희롱 사건: 피해자와 같은 성별의 위원이 3분의 1 이상인지(군인 징계령 제5조제3항, 2026-12-06 사용자 요청).
    반환 (안내 문장, 위법 소지 여부). 위원 성별을 다 알지 못하거나 피해자 성별을 모르면 확인을 부탁한다(계산하지 않음)."""
    if not _sexual_case(case) or not case.get("members"):
        return None
    vg = victim_gender(case)
    gs = [((m["fields"].get("gender") or {}).get("value")) for m in case["members"]]
    total = len(gs)
    if vg is None:
        return (C.GENDER_VICTIM_UNKNOWN, False)
    word = "여성" if vg == "여" else "남성"
    if any(g not in ("남", "여") for g in gs):
        return (C.GENDER_MEMBER_UNKNOWN.format(word=word), False)
    same = sum(1 for g in gs if g == vg)
    need = -(-total // 3)
    if same * 3 >= total:
        return (C.GENDER_OK.format(word=word, same=same, total=total), False)
    return (C.GENDER_SHORT.format(word=word, same=same, total=total, need=need, more=need - same), True)
