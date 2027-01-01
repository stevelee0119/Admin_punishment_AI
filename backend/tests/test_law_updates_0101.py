"""법령 개정 확인 도구(2027-01-01): 자료 패키지의 조문과 국가법령정보센터의 현행 조문을 견준다. 시험은 인터넷을 쓰지 않는다."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import check_law_updates as U  # noqa: E402

HEAD = "<html><title>가상령 &gt; 법령</title><script>lsiSeq : '123',</script>[시행 2026. 12. 10.] [대통령령 제200호, 2026. 12. 8., 일부개정]</html>"
DOC = {"doc_id": "D", "name": "가상령", "kind": "대통령령", "in_force_as_of": "2024-07-02", "promulgation": "대통령령 제100호, 2024. 7. 2., 일부개정"}


def jo(label, body, note=""):
    return (f'<div class="lawcon"><p class="pty1_p4"><input value="1"/><span class="bl"><label for="Y1"> {label} </label></span> {body}</p>'
            f'<p class="pty1_de2"><span class="sfon">{note}</span></p></div>')


def art(loc, title, text, start=None, end=None):
    return {"doc_id": "D", "article_locator": loc, "title": title, "text": text, "effective_from": start, "effective_to": end}


def net(body, head=HEAD):
    return lambda url: head if "InfoP.do" in url else body


def test_same_promulgation_and_date_needs_no_body():
    doc = {**DOC, "in_force_as_of": "2026-12-10", "promulgation": "대통령령 제200호, 2026. 12. 8., 일부개정"}
    r = U.check(doc, [], lambda url: HEAD if "InfoP.do" in url else (_ for _ in ()).throw(AssertionError("본문을 받지 않는다")))
    assert r.state == "same"


def test_changed_new_and_missing_articles_are_named():
    body = jo("제1조(목적)", "이 영은 <a>「군인사법」</a>에 따른다. &lt;개정 2026. 12. 8.&gt;") + jo("제2조(통보)", "① 세 가지를 통보한다.") + jo("제2조의2(신설)", "새 조문이다.")
    arts = [art("제1조", "목적", "이 영은 「군인사법」에 따른다."), art("제2조", "통보", "① 두 가지를 통보한다."), art("제3조", "옛것", "없어진 조문")]
    r = U.check(DOC, arts, net(body))
    assert r.state == "changed"
    assert r.current == ("2026-12-10", "대통령령 제200호, 2026. 12. 8., 일부개정")
    assert (r.changed, r.added, r.missing) == (["제2조"], ["제2조의2"], ["제3조"])


def test_revision_that_leaves_our_articles_alone_is_only_a_label_change():
    body = jo("제1조(목적)", "같은 글·내용이다.", "[전문개정 2020. 1. 1.]")
    r = U.check(DOC, [art("제1조", "목적", "같은 글ㆍ내용이다.\n[전문개정 2020. 1. 1.]")], net(body))
    assert (r.state, r.changed) == ("label", [])


def test_future_version_already_in_package_counts():
    """시행 예정이던 조문이 시행됐고 자료에 그 글이 이미 있으면 바뀐 것이 아니다."""
    arts = [art("제1조", "목적", "옛 글", end="2026-12-09"), art("제1조", "목적", "새 글", start="2026-12-10")]
    assert U.check(DOC, arts, net(jo("제1조(목적)", "새 글"))).state == "label"


def test_partial_package_does_not_list_every_other_article_as_new():
    body = "".join(jo(f"제{i}조(가)", "글") for i in range(1, 30))
    r = U.check(DOC, [art("제3조", "가", "글")], net(body))
    assert (r.state, r.added) == ("label", [])


def test_real_page_shapes():
    """실제 화면의 꼴(2027-01-01): 제목 안에 그림 링크가 든 조문(도로교통법 제44조), 다음 장 제목·부칙이 바로 뒤에 오는 조문(군인사법)."""
    link = '<a class="oneView" onclick="x(\'1\');" href="javascript:;">술에 취한 상태에서의 운전 금지</a>'
    body = (jo("제43조(가)", "글.") + '<p class="gtit" style="x">제3장 나</p>' + jo(f"제44조({link})", "운전하여서는 아니 된다.")
            + '<!-- 부칙 영역 --><p class="pty3"><a>부칙</a> 제1조(시행일) 공포한 날부터</p>')
    assert U.articles(body).keys() == {"제43조", "제44조"}
    arts = [art("제43조", "가", "글."), art("제44조", "나", "운전하여서는 아니 된다.")]
    assert U.check(DOC, arts, net(body)).state == "label"


def test_no_answer_is_not_reported_as_up_to_date():
    for head in ("", "<html>점검 중</html>"):
        assert U.check(DOC, [], net("", head)).state == "unknown"
    assert U.check(DOC, [art("제1조", "목적", "글")], net("")).state == "unknown"
    assert U.exit_code([U.Result("D", "가상령", "unknown")]) == 2
    assert U.exit_code([U.Result("D", "가상령", "unknown"), U.Result("E", "나", "changed")]) == 1
    assert U.exit_code([U.Result("D", "가상령", "same"), U.Result("E", "나", "label")]) == 0


def test_discipline_decree_is_the_december_2026_text():
    """군인 징계령 개정(대통령령 제36911호, 시행 2026. 12. 10.): 제8조·제22조의3. 군인사법 제59조제8항제3호와 짝이 되는 조문이다."""
    import json
    pk = ROOT / "packages/content/dev-package"
    doc = next(d for d in json.loads((pk / "package.json").read_text("utf-8"))["documents"] if d["doc_id"] == "DEC_MDD")
    assert (doc["in_force_as_of"], doc["promulgation"]) == ("2026-12-10", "대통령령 제36911호, 2026. 12. 8., 일부개정")
    arts = {a["article_locator"]: a for a in json.loads((pk / "articles.json").read_text("utf-8")) if a["doc_id"] == "DEC_MDD"}
    assert len(arts) == 42
    assert arts["제8조"]["title"] == "감사원의 조사와의 관계 등" and "대통령령으로 정하는 조사ㆍ수사 자료" in arts["제8조"]["text"]
    t = arts["제22조의3"]["text"]
    assert "제20조제2항제19호에 해당하는 행위" in t and "② 징계권자는 징계처분의 사유가 법 제59조제8항 각 호의 어느 하나에 해당하는 경우" in t
