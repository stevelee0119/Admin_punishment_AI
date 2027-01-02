"""코드·화면이 말하는 조문은 모두 지문 표에 있고, 지금 자료의 글과 같아야 한다(scripts/law_links.py).
법령을 고쳐 이 시험이 실패하면: 나온 위치의 기준·문구가 새 글에 맞는지 보고 고친 뒤 `--accept`로 지문을 새로 적는다."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("law_links", ROOT / "scripts/law_links.py")
LL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LL)


def test_every_cited_article_is_known_and_unchanged():
    assert LL.problems()[0] == []


def test_rule_places_exist():
    """규칙이 기댄다고 적은 항·호가 실제로 있다(없는 자리를 적으면 바뀌어도 모른다)."""
    from app.retrieval import relies  # noqa: PLC0415
    from app.rules import engine  # noqa: PLC0415
    for r in engine.REGISTRY:
        for ref in r.relies:
            article, unit = relies.split(ref)
            assert article in relies.KNOWN, (r.rule_id, ref)
            assert all(any(u.startswith(unit) for u in v) for v in relies.KNOWN[article]), (r.rule_id, ref)


def test_places_are_found_in_code_and_screens(tmp_path, monkeypatch):
    known = {"DEC_MDD:제9조": [], "ADM_3084:제38조": [], "ADM_3084:별표7": []}
    (tmp_path / "app").mkdir()
    (tmp_path / "web").mkdir()
    (tmp_path / "app/a.py").write_text('"""군인 징계령 제9조"""\nA = "징계령 제9조제1항과 훈령 별표 7"\nB = "ADM_3084:제99조"\n', "utf-8")
    (tmp_path / "web/b.tsx").write_text("// 훈령 제38조\nconst t = '훈령 제38조①';\n", "utf-8")
    monkeypatch.setattr(LL, "ROOT", tmp_path), monkeypatch.setattr(LL, "APP", tmp_path / "app"), monkeypatch.setattr(LL, "WEB", tmp_path / "web")
    used, lost = LL.places(known)
    assert used == {"DEC_MDD:제9조": ["app/a.py:2"], "ADM_3084:별표7": ["app/a.py:2"], "ADM_3084:제38조": ["web/b.tsx:2"]}
    assert lost == ["ADM_3084:제99조 (app/a.py:3)"]
