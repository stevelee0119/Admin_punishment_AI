"""AI 추천(2026-12-11, 2단계 의무 조항·건명 질문에 연결): 행위 문장 전체를 보고 의무 조항·징계건명 후보를 고른다.

AI는 목록의 조문 이름·건명 글만 고른다(번호로 답하게 하면 줄 번호와 조 번호를 섞음, 실측). 목록은 코드가 만든다(의무 조항: 군인복무기본법 제20~34조 원문 + 도로교통법 제44조, 건명: 별표 7·8 공식 건명).
목록에 없는 번호는 버리고, 문장은 예전처럼 코드가 조문 원문으로 만든다. AI가 없거나 답을 못 읽으면 규칙 결과(dialogue/duty·charges) 그대로.
"""
from __future__ import annotations

import re

from . import charges as CH, duty as DU

RTA = "도로교통법 제44조"
MAX_DUTY = 2
MAX_CHARGES = 3

DUTY_SYSTEM = (
    "당신은 군 징계업무 담당자를 돕습니다. 징계혐의자의 [행위]가 위반한 의무 조문을 [조문 목록]에서 고르세요.\n"
    "- 행위의 실제 내용(누가 누구에게 무엇을 했는지)을 보고 고르세요. 낱말이 비슷하다고 고르지 마세요.\n"
    "- 가장 알맞은 조문 1개, 함께 볼 만한 조문이 있으면 1개 더(최대 2개). 알맞은 순서로.\n"
    "- 목록에 있는 조문 이름만 그대로 씁니다. 형식: {\"조문\": [\"제21조\"]} 또는 {\"조문\": [\"제26조\", \"제27조\"]}"
)
CHARGE_SYSTEM = (
    "당신은 군 징계업무 담당자를 돕습니다. 징계혐의자의 [행위]에 붙일 징계건명을 [건명 목록]에서 고르세요.\n"
    "- 행위의 실제 내용을 보고 고르세요. 괄호 안 세부 항목이 행위와 맞는 건명이 먼저입니다.\n"
    "- 딱 맞는 세부 항목이 없으면 같은 의무의 '기타'·'그 밖의 비행사실'을 고르세요.\n"
    "- 알맞은 순서로 1~3개. 목록의 건명을 글자 그대로 옮겨 씁니다. 형식: {\"건명\": [\"(목록의 건명)\", \"(목록의 건명)\"]}"
)


def _gist(text: str, limit: int = 170) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= limit else t[:limit].rstrip() + "…"


def duty_catalog(db, act_date: str | None) -> list[tuple[str, str]]:
    """[(조문 번호, 목록에 보일 글)]. 행위일에 시행 중인 조문만."""
    out = []
    for a in DU.reference_articles(db, act_date):
        r = db.q("SELECT text FROM source_articles WHERE id = ?", (a["id"],))[0]
        out.append((a["article_locator"], f"{a['article_locator']}({a['title']}) {_gist(r['text'])}"))
    out.append((RTA, f"{RTA}(술에 취한 상태에서의 운전 금지) 누구든지 술에 취한 상태에서 자동차등을 운전하여서는 아니 된다."))
    return out


def _picks(raw, n: int, limit: int) -> list[int]:
    v = raw.get("번호") if isinstance(raw, dict) else None
    if isinstance(v, (int, str)):
        v = [v]
    out = []
    for x in v if isinstance(v, list) else []:
        try:
            i = int(str(x).strip())
        except ValueError:
            continue
        if 1 <= i <= n and i not in out:
            out.append(i)
    return out[:limit]


def _ask(ai, system: str, user: str):
    try:
        return ai.complete_json(system, user, {"required": ["번호"]}, 60)
    except Exception:  # noqa: BLE001 — 실패하면 규칙 결과를 쓴다
        return None


def _merge(ai_list: list[str], rule_list: list[str], limit: int) -> list[str]:
    """AI가 고른 순서를 따르되 규칙도 고른 것을 앞에 둔다. 남는 자리는 규칙 결과로.
    규칙의 첫째 후보는 반드시 남긴다(AI가 있을 때가 없을 때보다 나빠지지 않게 — 자리가 없으면 마지막 후보와 바꾼다)."""
    both = [x for x in ai_list if x in rule_list]
    rest = [x for x in ai_list if x not in both]
    out = (both + rest + [x for x in rule_list if x not in ai_list])[:limit]
    if rule_list and rule_list[0] not in out:
        out[-1] = rule_list[0]
    return out


def rule_duty(db, act_text: str, act_date: str | None) -> list[str]:
    recs = DU.recommend(db, None, act_date, act_text)
    return list(dict.fromkeys(RTA if "도로교통법" in r["label"] else m for r in recs
                              for m in (re.findall(r"제\d+조(?:의\d+)?", r["label"]) or [r["label"]])))


def duty_prompt(db, act_text: str, act_date: str | None) -> tuple[str, str, dict, int]:
    """의무 조항 추천 호출의 입력(지시문, 입력 글, 형식, 출력 한도). 미리 계산(dialogue/ahead)도 같은 입력을 쓴다."""
    cat = duty_catalog(db, act_date)
    user = "[조문 목록]\n" + "\n".join(f"- {line}" for _, line in cat) + f"\n\n[행위]\n{act_text}\n\n답:"
    return DUTY_SYSTEM, user, {"required": ["조문"]}, 60


def ai_duty(db, act_text: str, act_date: str | None, ai) -> list[str] | None:
    """조문은 목록 번호가 아니라 조문 이름으로 답하게 한다: 줄 번호와 조 번호가 한 줄에 함께 있으면 모델이 둘을 섞는다(2026-12-11 실측)."""
    cat = duty_catalog(db, act_date)
    system, user, schema, mt = duty_prompt(db, act_text, act_date)
    try:
        raw = ai.complete_json(system, user, schema, mt)
    except Exception:  # noqa: BLE001 — 실패하면 규칙 결과를 쓴다
        return None
    v = raw.get("조문") if isinstance(raw, dict) else None
    v = [v] if isinstance(v, str) else v if isinstance(v, list) else []
    keys = [k for k, _ in cat]
    out = []
    for x in v:
        t = re.sub(r"\s+", "", str(x))
        k = RTA if "도로교통법" in t else next((k for k in keys if re.match(re.escape(k) + r"(?!\d|의)", t)), None)
        if k and k not in out:
            out.append(k)
    return out[:MAX_DUTY]


FALLBACK_DUTY = "제27조"  # 제1항 제4호 '그 밖에 군기를 문란하게 하는 행위'


def with_fallback(picked: list[str]) -> list[str]:
    """사용자 결정(2026-12-11): 특정한 행위 유형에 해당하지 않는 부적절한 행위는 제27조 제1항 제4호로 추천한다.
    AI 지시문에 넣으면 다른 유형(음주운전 등)의 판단이 흔들려(실측: 적중 83 → 78) 코드가 마지막 후보로 덧붙인다."""
    return picked if FALLBACK_DUTY in picked else picked + [FALLBACK_DUTY]


def duty_articles(db, act_text: str, act_date: str | None, ai, mode: str = "merge") -> list[str]:
    rule = rule_duty(db, act_text, act_date)
    got = ai_duty(db, act_text, act_date, ai) if ai is not None else None
    if not got:
        return with_fallback(rule)
    return got if mode == "ai" else with_fallback(_merge(got, rule, 3))


def rule_charges(act: dict, cls: str | None, duty_text: str | None) -> list[str]:
    return [o["category"] for o in CH.recommend(act, cls, duty_text)]


def charge_prompt(act_text: str, cls: str | None, duty_label: str | None = None) -> tuple[str, str, dict, int]:
    """징계건명 추천 호출의 입력(미리 계산도 같은 입력을 쓴다)."""
    names = CH.official_names(cls)
    user = ("[건명 목록]\n" + "\n".join(f"- {n}" for n in names) + f"\n\n[행위]\n{act_text}\n"
            + (f"\n[고른 의무 조항]\n{duty_label}\n" if duty_label else "") + "\n답:")
    return CHARGE_SYSTEM, user, {"required": ["건명"]}, 200


def charge_text(act: dict) -> str:
    """건명 추천에 넣는 행위 글(charge_options와 같은 글)."""
    f = act["fields"]
    return " ".join(str((f.get(k) or {}).get("value")) for k in ("content", "specific") if (f.get(k) or {}).get("value"))


def ai_charges(act_text: str, cls: str | None, duty_label: str | None, ai) -> list[str] | None:
    """건명도 번호가 아니라 건명 글로 답하게 한다: 번호로 답하게 하면 지시문의 보기 번호를 그대로 따라 쓴다(2026-12-11 실측).
    목록에 글자 그대로(띄어쓰기·가운뎃점 차이만 허용) 있는 건명만 받는다."""
    names = CH.official_names(cls)
    system, user, schema, mt = charge_prompt(act_text, cls, duty_label)
    try:
        raw = ai.complete_json(system, user, schema, mt)
    except Exception:  # noqa: BLE001 — 실패하면 규칙 결과를 쓴다
        return None
    v = raw.get("건명") if isinstance(raw, dict) else None
    v = [v] if isinstance(v, str) else v if isinstance(v, list) else []
    out = []
    for x in v:
        k = CH.match_official(str(x), cls)
        if k and k in names and k not in out:
            out.append(k)
    return out[:MAX_CHARGES]


def charge_names(db, act: dict, cls: str | None, duty_text: str | None, ai, mode: str = "merge", duty_label: str | None = None) -> list[str]:
    rule = rule_charges(act, cls, duty_text)
    f = act["fields"]
    text = " ".join(str((f.get(k) or {}).get("value")) for k in ("content", "specific") if (f.get(k) or {}).get("value"))
    got = ai_charges(text, cls, duty_label, ai) if ai is not None else None
    if not got:
        return rule
    return got if mode == "ai" else _merge(got, rule, MAX_CHARGES)


# ---------- 프로그램 연결(2026-12-11 사용자 결정 '연결') ----------
# 2단계 의무 조항·건명 질문: 규칙 추천에 AI 추천을 합쳐 보인다. 규칙의 첫째 후보는 항상 남기고, AI만 고른 후보는
# 'AI 추천 · 확인 필요'로 표시한다. 제27조 제1항 제4호는 마지막 후보로 항상(AI가 없어도). 문장은 코드가 조문 원문으로 만든다.
AI_REASON = "AI 추천 · 확인 필요"
FALLBACK_REASON = "특정한 의무 유형에 해당하지 않는 부적절한 행위에 쓰는 조항이에요."


def _arts_of(o: dict) -> set[str]:
    if "도로교통법" in o.get("label", ""):
        return {RTA}
    return set(re.findall(r"제\d+조(?:의\d+)?", o.get("label", "")))


def _ai_duty_option(db, art: str, act_date: str | None) -> dict | None:
    """AI가 고른 조문 하나 → 후보. 호를 골라야 문장이 되는 조문(제31·33조)은 짐작하지 않고 버린다.
    제27조는 특정 유형이 없는 행위의 조항(제1항 제4호)으로 쓴다(사용자 결정 2026-12-11)."""
    if art == RTA:
        pat, aid, text = DU.FIXED[0]
        return {"label": "도로교통법 제44조 제1항", "reason": AI_REASON, "text": text, "articles": [aid], "ai": True}
    if art == FALLBACK_DUTY:
        return None  # 마지막 후보(제1항 제4호)로 덧붙인다
    refs = DU._cited_refs(db, art, act_date)  # noqa: SLF001
    if not refs or any(isinstance(r, dict) for r in refs):
        return None
    b = DU._build(db, refs, act_date)  # noqa: SLF001
    return {**b, "reason": AI_REASON, "ai": True} if b else None


def fallback_duty(db, act_date: str | None) -> dict | None:
    b = DU._build(db, [(FALLBACK_DUTY, 1, 4)], act_date)  # noqa: SLF001
    return {**b, "reason": FALLBACK_REASON, "fallback": True} if b else None


KEEP_RULE = 1  # 반드시 남기는 규칙 후보 수(2026-12-11 실측용: 2로 재 봄 — scripts/eval_recommend.py --keep-rule)


def merge_options(ai_opts: list[dict], rule_opts: list[dict], limit: int, key) -> list[dict]:
    """_merge와 같은 차례(둘 다 고른 것 → AI만 → 나머지 규칙), 규칙 앞 KEEP_RULE개 후보는 반드시 남긴다
    (빠졌으면 뒤에서부터 AI만 고른 후보와 바꾼다)."""
    rk = [key(o) for o in rule_opts]
    both = [o for o in ai_opts if key(o) in rk]
    rest = [o for o in ai_opts if key(o) not in rk]
    out, seen = [], set()
    for o in both + rest + rule_opts:
        k = key(o)
        if k in seen:
            continue
        seen.add(k)
        out.append(next((r for r in rule_opts if key(r) == k), o))  # 규칙 후보는 규칙의 이유·문장 그대로
    out = out[:limit]
    for r in rule_opts[:KEEP_RULE]:
        if key(r) in [key(o) for o in out]:
            continue
        keep = {key(x) for x in rule_opts[:KEEP_RULE]}
        i = next((j for j in range(len(out) - 1, -1, -1) if key(out[j]) not in keep), None)
        if i is None:
            break
        out[i] = r
    return out


def duty_options(db, act_text: str | None, act_date: str | None, category: str | None, ai=None) -> list[dict]:
    """화면에 보일 의무 조항 후보(번호 순). ai는 complete_json을 가진 모델(없으면 규칙 + 마지막 후보)."""
    rule = DU.recommend(db, category, act_date, act_text)
    picked = ai_duty(db, act_text, act_date, ai) if ai is not None and act_text else None
    out = rule
    if picked:
        ai_opts = []
        for art in picked:
            o = next((r for r in rule if art in _arts_of(r)), None) or _ai_duty_option(db, art, act_date)
            if o is not None and o not in ai_opts:
                ai_opts.append(o)
        out = merge_options(ai_opts, rule, 3, lambda o: o["label"]) if ai_opts else rule
    if not any(FALLBACK_DUTY in _arts_of(o) for o in out):
        fb = fallback_duty(db, act_date)
        if fb:
            out = [*out, fb]
    return out


def charge_options(act: dict, cls: str | None, duty_text: str | None, ai=None) -> list[dict]:
    """화면에 보일 징계건명 후보(최대 3개, 별표 7·8 공식 건명만)."""
    rule = CH.recommend(act, cls, duty_text)
    if ai is None:
        return rule
    text = charge_text(act)
    names = ai_charges(text, cls, None, ai) if text else None
    if not names:
        return rule
    ai_opts = []
    for n in names:
        o = next((r for r in rule if r["category"] == n), None)
        if o is None:
            table = "별표 7" if n in CH.official_names("officer") else "별표 8"
            if cls is None and n in CH.official_names("officer") and n in CH.official_names("enlisted"):
                table = "별표 7·8"
            o = {"category": n, "reason": AI_REASON, "example_id": None, "basis": f"훈령 제3조 · {table}", "ai": True,
                 **({"ref": r} if (r := CH.handbook_ref(n)) else {})}
        ai_opts.append(o)
    return merge_options(ai_opts, rule, MAX_CHARGES, lambda o: o["category"])  # 규칙 첫째 후보(경고 포함)는 항상 남는다
