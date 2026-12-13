"""평가 세트의 기대값 가운데 그 사건 기록에 없는 칸(작성자는 기록의 칸 목록을 보지 못함)을 행위 내용 문장의 낱말 기대로 옮긴다.
문장을 보지 않고 사건(variant)별 기록의 칸 목록만으로 기계적으로 바꾼다(개발·봉인 세트에 똑같이). 2026-12-14.
쓰기: python scripts/eval_absent_fields.py <세트.json> <기록 칸.json>  → 같은 파일에 쓰고 바꾼 건수만 출력."""
import json
import re
import sys

MOVABLE = ("means", "amount", "target", "location", "count_text")


def convert(case: dict, fields: dict) -> bool:
    exp, changed = case.get("expect") or {}, False
    for key in list(exp):
        m = re.fullmatch(r"act(\d+)/(\w+)", key)
        if not m or m.group(2) not in MOVABLE:
            continue
        acts = fields.get(case["variant"]) or []
        i = int(m.group(1)) - 1
        if i < len(acts) and m.group(2) in acts[i]:
            continue
        v = exp.pop(key)
        words = [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str)]
        words = [x if x[:1] in "*!" else "*" + x for x in words]
        ck = f"act{m.group(1)}/content"
        cur = exp.get(ck)
        cur = [] if cur is None else (cur if isinstance(cur, list) else [cur])
        exp[ck] = cur + words if (len(cur + words) > 1) else words[0]
        if isinstance(exp[ck], list) and not any(x.startswith("!") for x in exp[ck]):
            exp[ck] = "*" + "|".join(x[1:] for x in exp[ck])  # 목록은 '그중 하나'로 읽히므로 모두 들어야 하는 '*a|b'로
        changed = True
    return changed


if __name__ == "__main__":
    path, rec = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8"))
    data = json.load(open(path, encoding="utf-8"))
    n = sum(convert(c, rec) for c in data["cases"])
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(path, "바꾼 사례", n)
