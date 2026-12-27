"""서식 묶음(form set): 어떤 규정의 어떤 서식 파일을 어떤 업무 역할에 쓰는지 선언한 자료(packages/content/form-sets/<묶음>/formset.json).

- 지금은 국방부 훈령 별지 묶음(mnd-hunryeong-3084)을 쓴다. 육군 규정 서식으로 바꿀 때는 새 묶음을 만들고 DA_FORM_SET으로 고른다.
- 서식의 이름·별지 번호·파일·단계·앵커(채울 칸의 표지 문구)는 모두 선언에 있다. 코드는 역할(role)별 '쓸 값'만 만든다.
- 고른 묶음에 없는 역할의 문서는 보여 주지 않는다(다른 묶음의 서식으로 대신하지 않음).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..config import env_str
from ..resources import content_root

DEFAULT_SET = "mnd-hunryeong-3084"
KINDS = ("official_public", "attachment", "pending_form")  # pending_form: 육군규정 서식 대기(배치만, 2026-12-05)


class FormSetError(Exception):
    pass


def sets_dir() -> Path:
    return content_root() / "form-sets"


def active_set_id() -> str:
    return (env_str("DA_FORM_SET") or DEFAULT_SET).strip()


def load(set_id: str | None = None, base: Path | None = None) -> dict:
    """선언을 읽고 기본 형식을 점검한다. base는 시험용(다른 자료 폴더)."""
    set_id = set_id or active_set_id()
    base = base or sets_dir()
    path = base / set_id / "formset.json"
    if not path.is_file():
        raise FormSetError(f"서식 묶음 '{set_id}'을(를) 찾지 못했습니다.")
    data = json.loads(path.read_text("utf-8"))
    if data.get("set_id") != set_id:
        raise FormSetError(f"서식 묶음 선언의 set_id가 폴더 이름과 다릅니다: {data.get('set_id')}")
    seen = set()
    for f in data.get("forms", []):
        for k in ("doc", "role", "kind", "label", "title", "steps", "condition"):
            if k not in f:
                raise FormSetError(f"{f.get('doc')}: '{k}' 항목이 없습니다.")
        if f["kind"] not in KINDS:
            raise FormSetError(f"{f['doc']}: 알 수 없는 kind {f['kind']}")
        if f["doc"] in seen:
            raise FormSetError(f"{f['doc']}: 문서 번호가 겹칩니다.")
        seen.add(f["doc"])
        if f["kind"] == "official_public" and not f.get("file"):
            raise FormSetError(f"{f['doc']}: 서식 파일(file)이 없습니다.")
    data["_base"] = str(base / set_id)
    return data


def form_path(data: dict, form: dict) -> Path:
    """'file'은 packages/content 기준 상대 경로다. 묶음 폴더 안 파일은 './이름.hwpx'로 적는다."""
    rel = form["file"]
    if rel.startswith("./"):
        return Path(data["_base"]) / rel[2:]
    return content_root() / rel


def check(data: dict) -> list[str]:
    """선언 점검: 파일 존재·sha256 일치·모든 앵커가 서식 파일에 있음. 문제 목록을 돌려준다(빈 목록이면 통과)."""
    from . import official  # noqa: PLC0415
    problems = []
    for f in data["forms"]:
        if f["kind"] != "official_public":
            continue
        p = form_path(data, f)
        if not p.is_file():
            problems.append(f"{f['doc']}: 파일 없음 {f['file']}")
            continue
        raw = p.read_bytes()
        if f.get("sha256") and hashlib.sha256(raw).hexdigest() != f["sha256"]:
            problems.append(f"{f['doc']}: sha256 불일치(서식 파일이 바뀜) {f['file']}")
        problems += [f"{f['doc']}: {e}" for e in official.check_anchors(raw, f.get("anchors") or {})]
    return problems
