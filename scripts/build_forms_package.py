"""내려받은 공개 별표·별지 PDF 본문 → 검색용 '서식 원문' 패키지.

입력: packages/content/raw/forms/manifest.json, <doc_id>/<번호>.txt (fetch_forms.py 결과)
출력: packages/content/dev-package-forms/{package.json, articles.json, attachments.json}

- 서식의 항목명·고정 문구를 검색할 수 있게 PDF 텍스트를 넣는다. 표 배치는 텍스트 추출이라 보존되지 않는다.
- 원본 HWP 파일은 raw/forms에 그대로 보관한다(HWPX 템플릿 변환 전 원본).

- 끝에 서식 묶음 선언(packages/content/form-sets)의 앵커 점검(scripts/check_form_sets.py)을 함께 돌린다.

사용: python3 -I scripts/build_forms_package.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "packages/content/raw/forms"
OUT = ROOT / "packages/content/dev-package-forms"
DOC_ID = "FORM_TEXT"
DOC_NAMES = {"RUL_MDD": "군인 징계령 시행규칙", "ADM_3084": "국방부 군인·군무원 징계업무처리 훈령",
             "ADM_2795": "(국방부) 적극행정공무원 소명·소송 지원 지침"}


def main() -> int:
    man = json.loads((RAW / "manifest.json").read_text("utf-8"))
    articles = []
    missing = []
    for f in man["forms"]:
        pdf = f["files"].get("pdf", {})
        if "path" not in pdf:
            missing.append(f["id"])
            continue
        txt_path = ROOT / pdf["path"].replace(".pdf", ".txt")
        text = txt_path.read_text("utf-8") if txt_path.exists() else ""
        text = "\n".join(re.sub(r"[ \t]{2,}", "  ", ln).rstrip() for ln in text.splitlines() if ln.strip())
        if not text:
            missing.append(f["id"])
            continue
        label = f"{f['kind']} {f['number']}"
        articles.append({
            "id": f"{DOC_ID}:{f['id']}", "doc_id": DOC_ID, "document_name": f"{DOC_NAMES.get(f['doc_id'], f['doc_id'])} {label}",
            "document_kind": "서식 원문(PDF 텍스트 추출)", "article_locator": label, "title": f["title"], "chapter": DOC_NAMES.get(f["doc_id"]),
            "text": text[:12000], "effective_from": None, "effective_to": None, "source_url": pdf["download_url"],
            "source_origin": "law.go.kr 별표·별지 PDF", "retrieved_at": man["retrieved_at"], "review_state": "under_review",
        })
    raw = (RAW / "manifest.json").read_bytes()
    pkg = {
        "package_id": "dev-public-forms-2026-11-29", "version": "0.1.0-dev", "profile": "development", "review_state": "under_review",
        "notice": "공개 법령·훈령의 별표·별지 서식 PDF에서 추출한 텍스트다. 표 배치는 보존되지 않으며 원본 HWP는 별도 보관한다. "
                  "공식 서식 사용 여부는 법무 검토로 확정한다.",
        "documents": [{"doc_id": DOC_ID, "name": "공개 별표·별지 서식 원문", "kind": "서식 원문(PDF 텍스트 추출)", "issuer": "국방부",
                       "url": "https://www.law.go.kr", "in_force_as_of": "각 서식 소관 법령 기준", "promulgation": "",
                       "raw_sha256": hashlib.sha256(raw).hexdigest(), "retrieved_at": man["retrieved_at"],
                       "article_count": len(articles), "attachment_count": 0, "missing_text": missing}],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "package.json").write_text(json.dumps(pkg, ensure_ascii=False, indent=2), "utf-8")
    (OUT / "articles.json").write_text(json.dumps(articles, ensure_ascii=False, indent=1), "utf-8")
    (OUT / "attachments.json").write_text("[]", "utf-8")
    print(f"서식 원문: {len(articles)}개, 텍스트 없음 {len(missing)}개 {missing}")
    return check_form_sets()


def check_form_sets() -> int:
    """서식 묶음 선언(form-sets)의 앵커가 서식 파일에 모두 있는지 함께 점검한다(서식 개정 감지). 백엔드 가상환경이 필요하다."""
    import subprocess  # noqa: PLC0415
    py = ROOT / "backend/.venv/bin/python"
    if not py.exists():
        py = ROOT / "backend/.venv/Scripts/python.exe"
    if not py.exists():
        print("서식 묶음 점검: 백엔드 가상환경이 없어 건너뜀(미실시). backend/.venv에서 scripts/check_form_sets.py를 실행하세요.")
        return 0
    return subprocess.call([str(py), "-I", str(ROOT / "scripts/check_form_sets.py")])


if __name__ == "__main__":
    sys.exit(main())
