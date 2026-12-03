"""개발용 예시 HWPX 템플릿 생성기 (PRD §10.2).

공식 서식 원본이 없을 때만 사용한다. 본문 첫 줄과 파일 메타에 `개발용 예시 / 공식 서식 아님`을 넣고
production 프로필에서는 사용하지 않는다.

주의: 최소 OWPML 구성이며 실제 한컴 한글에서 열리는지는 Windows/한글 환경에서 시험해야 한다(미실시).
"""
from __future__ import annotations

import functools
from xml.sax.saxutils import escape

from .hwpx import write_package

DEV_BANNER = "개발용 예시 / 공식 서식 아님"

NS = (
    'xmlns:ha="http://www.hancom.co.kr/hwpml/2011/app" '
    'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
    'xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
    'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core" '
    'xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head" '
    'xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf" '
    'xmlns:opf="http://www.idpf.org/2007/opf/"'
)

_LANGS = ("HANGUL", "LATIN", "HANJA", "JAPANESE", "OTHER", "SYMBOL", "USER")


def _header() -> str:
    fontfaces = "".join(
        f'<hh:fontface lang="{lang}" fontCnt="1"><hh:font id="0" face="맑은 고딕" type="TTF" isEmbedded="0"/></hh:fontface>'
        for lang in _LANGS
    )
    lang_attrs = " ".join(f'{k.lower()}="0"' for k in _LANGS)
    ratio = " ".join(f'{k.lower()}="100"' for k in _LANGS)
    zero = " ".join(f'{k.lower()}="0"' for k in _LANGS)
    char_pr = (
        '<hh:charPr id="{id}" height="{h}" textColor="#000000" shadeColor="none" useFontSpace="0" useKerning="0" '
        'symMark="NONE" borderFillIDRef="1">'
        f"<hh:fontRef {lang_attrs}/><hh:ratio {ratio}/><hh:spacing {zero}/><hh:relSz {ratio}/><hh:offset {zero}/>"
        "{bold}</hh:charPr>"
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<hh:head {NS} version="1.4" secCnt="1">'
        '<hh:beginNum page="1" footnote="1" endnote="1" pic="1" tbl="1" equation="1"/>'
        "<hh:refList>"
        f'<hh:fontfaces itemCnt="{len(_LANGS)}">{fontfaces}</hh:fontfaces>'
        '<hh:borderFills itemCnt="1"><hh:borderFill id="1" threeD="0" shadow="0" centerLine="NONE" breakCellSeparateLine="0">'
        '<hh:slash type="NONE" Crooked="0" isCounter="0"/><hh:backSlash type="NONE" Crooked="0" isCounter="0"/>'
        '<hh:leftBorder type="NONE" width="0.1 mm" color="#000000"/><hh:rightBorder type="NONE" width="0.1 mm" color="#000000"/>'
        '<hh:topBorder type="NONE" width="0.1 mm" color="#000000"/><hh:bottomBorder type="NONE" width="0.1 mm" color="#000000"/>'
        '<hh:diagonal type="SOLID" width="0.1 mm" color="#000000"/></hh:borderFill></hh:borderFills>'
        '<hh:charProperties itemCnt="3">'
        + char_pr.format(id=0, h=1000, bold="")
        + char_pr.format(id=1, h=1600, bold="<hh:bold/>")
        + char_pr.format(id=BOLD_CHAR, h=1000, bold="<hh:bold/>")
        + "</hh:charProperties>"
        '<hh:tabProperties itemCnt="1"><hh:tabPr id="0" autoTabLeft="0" autoTabRight="0"/></hh:tabProperties>'
        + _para_props()
        +         '<hh:styles itemCnt="1"><hh:style id="0" type="PARA" name="바탕글" engName="Normal" paraPrIDRef="0" charPrIDRef="0" '
        'nextStyleIDRef="0" langID="1042" lockForm="0"/></hh:styles>'
        "</hh:refList>"
        '<hh:compatibleDocument targetProgram="HWP201X"><hh:layoutCompatibility/></hh:compatibleDocument>'
        "</hh:head>"
    )


BOLD_CHAR = 2  # 본문 크기 굵은 글자(붙임 「징계혐의사실」의 '1. 품위유지의무위반(기타)' 건명 줄, 2026-12-03 사용자 요청)
BOLD_MARK = "\u0001"  # 목록 값의 줄 앞에 붙이면 그 줄을 굵게 쓴다(hwpx.fill_section)


def _para_props() -> str:
    def one(pid: int, align: str) -> str:
        return (
            f'<hh:paraPr id="{pid}" tabPrIDRef="0" condense="0" fontLineHeight="0" snapToGrid="1" '
            f'suppressLineNumbers="0" checked="0"><hh:align horizontal="{align}" vertical="BASELINE"/>'
            '<hh:heading type="NONE" idRef="0" level="0"/>'
            '<hh:breakSetting breakLatinWord="KEEP_WORD" breakNonLatinWord="KEEP_WORD" widowOrphan="0" keepWithNext="0" '
            'keepLines="0" pageBreakBefore="0" lineWrap="BREAK"/>'
            '<hh:margin><hc:intent value="0" unit="HWPUNIT"/><hc:left value="0" unit="HWPUNIT"/><hc:right value="0" unit="HWPUNIT"/>'
            '<hc:prev value="0" unit="HWPUNIT"/><hc:next value="0" unit="HWPUNIT"/></hh:margin>'
            '<hh:lineSpacing type="PERCENT" value="160" unit="HWPUNIT"/>'
            '<hh:border borderFillIDRef="1" offsetLeft="0" offsetRight="0" offsetTop="0" offsetBottom="0" connect="0" ignoreMargin="0"/>'
            "</hh:paraPr>"
        )
    # 0: 본문(양쪽 정렬), 1: 가운데(붙임 문서 제목)
    return '<hh:paraProperties itemCnt="2">' + one(0, "JUSTIFY") + one(1, "CENTER") + "</hh:paraProperties>"


def _para(pid: int, text: str, char_pr: int = 0, first: bool = False, para_pr: int = 0) -> str:
    sec = ""
    if first:
        sec = (
            '<hp:secPr id="" textDirection="HORIZONTAL" spaceColumns="1134" tabStop="8000" tabStopVal="4000" tabStopUnit="HWPUNIT" '
            'outlineShapeIDRef="1" memoShapeIDRef="0" textVerticalWidthHead="0" masterPageCnt="0">'
            '<hp:grid lineGrid="0" charGrid="0" wonggojiFormat="0"/>'
            '<hp:startNum pageStartsOn="BOTH" page="0" pic="0" tbl="0" equation="0"/>'
            '<hp:visibility hideFirstHeader="0" hideFirstFooter="0" hideFirstMasterPage="0" border="SHOW_ALL" fill="SHOW_ALL" '
            'hideFirstPageNum="0" hideFirstEmptyLine="0" showLineNumber="0"/>'
            '<hp:pagePr landscape="WIDELY" width="59528" height="84186" gutterType="LEFT_ONLY">'
            '<hp:margin header="4252" footer="4252" gutter="0" left="8504" right="8504" top="5668" bottom="4252"/></hp:pagePr>'
            "</hp:secPr>"
        )
    return (
        f'<hp:p id="{pid}" paraPrIDRef="{para_pr}" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">'
        f'<hp:run charPrIDRef="{char_pr}">{sec}<hp:t>{escape(text)}</hp:t></hp:run></hp:p>'
    )


# ---- 한글이 만든 서식을 바탕으로 한 붙임 문서(2026-12-03) ----
# 앞의 최소 OWPML 머리(글자·문단 모양 몇 개만 둔 header)는 한컴 한글에서 열 때 'R6025 pure virtual function call'로 멈출 수 있다
# (사용자 점검: '한글로 열기'). 그래서 실제 한글이 저장한 공개 서식(별지 제1호)의 머리 정의·쪽 설정을 그대로 쓰고,
# 본문 문단만 새로 쓴다. 글자 모양(맑은 고딕 10pt·제목 16pt 굵게·본문 굵게)과 문단 모양(양쪽·가운데)은 원본 정의를 복제해 덧붙인다.
BASE_FORM = "raw/forms/ADM_3084/별지1.hwpx"
_BODY_CHAR_SRC, _PARA_SRC = "18", "14"
_FONT = "맑은 고딕"


def _base_path():
    from ..resources import content_root  # noqa: PLC0415
    return content_root() / BASE_FORM


def _block(s: str, tag: str, ident: str) -> str:
    i = s.find(f'<hh:{tag} id="{ident}"')
    j = s.find(f"</hh:{tag}>", i)
    if i < 0 or j < 0:
        raise ValueError(f"바탕 서식에 {tag} {ident}가 없습니다")
    return s[i:j + len(f"</hh:{tag}>")]


def _bump(s: str, tag: str, add: str) -> tuple[str, int]:
    """<hh:{tag} itemCnt="N"> 목록 끝에 add를 붙이고 itemCnt를 늘린다. 덧붙이기 전 N을 돌려준다."""
    import re  # noqa: PLC0415
    m = re.search(rf'<hh:{tag} itemCnt="(\d+)">', s)
    n = int(m.group(1))
    end = s.find(f"</hh:{tag}>", m.end())
    count = add.count("<hh:" + tag.replace("Properties", "Pr") + " ")
    s = s[:end] + add + s[end:]
    return s[:m.start()] + f'<hh:{tag} itemCnt="{n + count}">' + s[m.end():], n


def based_header(header: str) -> tuple[str, dict]:
    import re  # noqa: PLC0415
    # 1) 언어별 글꼴 목록 끝에 맑은 고딕을 더한다
    font_ids: dict[str, int] = {}

    def add_font(m):
        lang, cnt, body = m.group(1), int(m.group(2)), m.group(3)
        font_ids[lang.lower()] = cnt
        font = (f'<hh:font id="{cnt}" face="{_FONT}" type="TTF" isEmbedded="0"><hh:typeInfo familyType="FCAT_GOTHIC" weight="6" '
                'proportion="0" contrast="0" strokeVariation="1" armStyle="1" letterform="1" midline="1" xHeight="1"/></hh:font>')
        return f'<hh:fontface lang="{lang}" fontCnt="{cnt + 1}">{body}{font}</hh:fontface>'
    header = re.sub(r'<hh:fontface lang="(\w+)" fontCnt="(\d+)">(.*?)</hh:fontface>', add_font, header, flags=re.S)
    # 2) 글자 모양: 본문(10pt), 제목(16pt 굵게), 본문 굵게
    src = _block(header, "charPr", _BODY_CHAR_SRC)
    n_char = int(re.search(r'<hh:charProperties itemCnt="(\d+)">', header).group(1))

    def char(cid: int, height: int, bold: bool) -> str:
        c = re.sub(r'<hh:charPr id="\d+" height="\d+"', f'<hh:charPr id="{cid}" height="{height}"', src, count=1)
        c = re.sub(r"<hh:fontRef [^>]*/>", "<hh:fontRef " + " ".join(f'{k}="{v}"' for k, v in font_ids.items()) + "/>", c)
        c = re.sub(r"<hh:spacing [^>]*/>", "<hh:spacing " + " ".join(f'{k}="0"' for k in font_ids) + "/>", c)
        c = c.replace("<hh:bold/>", "").replace("<hh:italic/>", "")
        if bold:
            c = c.replace("<hh:underline", "<hh:bold/><hh:underline", 1)
        return c
    ids = {"body": n_char, "title": n_char + 1, "bold": n_char + 2}
    header, _ = _bump(header, "charProperties", char(ids["body"], 1000, False) + char(ids["title"], 1600, True) + char(ids["bold"], 1000, True))
    # 3) 문단 모양: 양쪽 정렬·가운데 정렬(들여쓰기·여백 없음, 줄 간격 160%)
    psrc = _block(header, "paraPr", _PARA_SRC)
    n_para = int(re.search(r'<hh:paraProperties itemCnt="(\d+)">', header).group(1))

    def para(pid: int, align: str) -> str:
        q = re.sub(r'<hh:paraPr id="\d+"', f'<hh:paraPr id="{pid}"', psrc, count=1)
        q = re.sub(r'<hh:align horizontal="\w+"', f'<hh:align horizontal="{align}"', q)
        q = re.sub(r'(<hc:(?:intent|left|right|prev|next) value=")-?\d+(")', r"\g<1>0\g<2>", q)
        return q
    ids.update(justify=n_para, center=n_para + 1)
    header, _ = _bump(header, "paraProperties", para(ids["justify"], "JUSTIFY") + para(ids["center"], "CENTER"))
    return header, ids


def _hp(pid: int, para_pr: int, char_pr: int, text: str, head: str = "") -> str:
    return (f'<hp:p id="{pid}" paraPrIDRef="{para_pr}" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">'
            f'<hp:run charPrIDRef="{char_pr}">{head}<hp:t>{escape(text)}</hp:t></hp:run></hp:p>')


def _build_on_base(base: bytes, title: str, lines: list[tuple[str, str]], banner: str | None) -> bytes:
    from .hwpx import read_package  # noqa: PLC0415
    pk = read_package(base)
    header, ids = based_header(pk["Contents/header.xml"].decode("utf-8"))
    sec = pk["Contents/section0.xml"].decode("utf-8")
    root_open = sec[sec.find("<hs:sec"):sec.find(">", sec.find("<hs:sec")) + 1]
    first_run = sec[sec.find("<hp:secPr"):sec.find("</hp:ctrl>") + len("</hp:ctrl>")]  # 쪽 설정(secPr)·단 정의(colPr)
    if not first_run.startswith("<hp:secPr") or "<hp:colPr" not in first_run:
        raise ValueError("바탕 서식의 쪽 설정을 찾지 못했습니다")
    paras = []
    if banner:
        paras.append(_hp(0, ids["justify"], ids["body"], banner, first_run))
    paras.append(_hp(1, ids["justify"] if banner else ids["center"], ids["title"], title, "" if banner else first_run))
    pid = 3
    for label, key in lines:
        if label:
            paras.append(_hp(pid, ids["justify"], ids["body"], label))
        paras.append(_hp(pid + 1, ids["justify"], ids["body"], "{{" + key + "}}"))
        pid += 2
    pk["Contents/section0.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>' + root_open + "".join(paras) + "</hs:sec>").encode()
    pk["Contents/header.xml"] = header.encode()
    pk["Preview/PrvText.txt"] = f"{banner or ''}\r\n{title}".encode("utf-8")
    pk.pop("Preview/PrvImage.png", None)
    hpf = pk["Contents/content.hpf"].decode("utf-8")
    import re  # noqa: PLC0415
    hpf = re.sub(r"<opf:title\s*/>|<opf:title>.*?</opf:title>", f"<opf:title>{escape(title)}{f' ({banner})' if banner else ''}</opf:title>", hpf, count=1)
    hpf = re.sub(r'<opf:meta name="(creator|lastsaveby|keyword|description|date|CreatedDate|ModifiedDate)" content="text">[^<]*</opf:meta>',
                 r'<opf:meta name="\1" content="text"></opf:meta>', hpf)
    pk["Contents/content.hpf"] = hpf.encode()
    return write_package(pk)


@functools.lru_cache(maxsize=1)
def bold_char_id() -> int:
    """붙임 문서의 굵은 본문 글자 모양 번호(hwpx.fill_section의 BOLD_MARK 줄)."""
    try:
        return based_header(_base_header())[1]["bold"]
    except (OSError, ValueError, KeyError, AttributeError):
        return BOLD_CHAR


def _base_header() -> str:
    from .hwpx import read_package  # noqa: PLC0415
    return read_package(_base_path().read_bytes())["Contents/header.xml"].decode("utf-8")


def build_template(title: str, lines: list[tuple[str, str]], banner: str | None = DEV_BANNER) -> bytes:
    """lines: (라벨, 자리표시자 key). 라벨 문단 다음에 값 문단을 둔다.
    한글이 만든 바탕 서식이 있으면 그 머리 정의 위에 만들고(한글 호환), 없을 때만 최소 구성으로 만든다."""
    base = _base_path()
    if base.is_file():
        return _build_on_base(base.read_bytes(), title, lines, banner)
    return build_minimal(title, lines, banner)


def build_minimal(title: str, lines: list[tuple[str, str]], banner: str | None = DEV_BANNER) -> bytes:
    """최소 OWPML 구성(바탕 서식이 없을 때만). 한컴 한글 호환은 보장하지 않는다."""
    # 붙임 문서(공식 서식이 '붙임'으로 지정했지만 양식이 없는 문서)는 개발용 표시 없이 제목과 본문만 둔다.
    # 붙임 문서는 제목을 가운데 정렬한다(2026-12-03 사용자 요청: '징계혐의사실' 표기는 문서 중앙).
    paras = ([_para(1, banner, first=True)] if banner else []) + [_para(2, title, char_pr=1, first=not banner, para_pr=0 if banner else 1)]
    pid = 3
    for label, key in lines:
        if label:
            paras.append(_para(pid, label, char_pr=0))
        paras.append(_para(pid + 1, "{{" + key + "}}"))
        pid += 2
    section = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><hs:sec {NS}>' + "".join(paras) + "</hs:sec>"
    content_hpf = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<opf:package {NS} version="" unique-identifier="" id="">'
        f"<opf:metadata><opf:title>{escape(title)}{f' ({banner})' if banner else ''}</opf:title><opf:language>ko</opf:language></opf:metadata>"
        "<opf:manifest>"
        '<opf:item id="header" href="Contents/header.xml" media-type="application/xml"/>'
        '<opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/>'
        '<opf:item id="settings" href="settings.xml" media-type="application/xml"/>'
        "</opf:manifest>"
        '<opf:spine><opf:itemref idref="header" linear="yes"/><opf:itemref idref="section0" linear="yes"/></opf:spine>'
        "</opf:package>"
    )
    container = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<ocf:container xmlns:ocf="urn:oasis:names:tc:opendocument:xmlns:container" '
        'xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf"><ocf:rootfiles>'
        '<ocf:rootfile full-path="Contents/content.hpf" media-type="application/hwpml-package+xml"/>'
        "</ocf:rootfiles></ocf:container>"
    )
    version = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<hv:HCFVersion xmlns:hv="http://www.hancom.co.kr/hwpml/2011/version" tagetApplication="WORDPROCESSOR" '
        'major="5" minor="1" micro="0" buildNumber="1" os="1" xmlVersion="1.4" application="Hancom Office Hangul" appVersion="11"/>'
    )
    settings = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<ha:HWPApplicationSetting xmlns:ha="http://www.hancom.co.kr/hwpml/2011/app" '
        'xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0"><ha:CaretPosition listIDRef="0" paraIDRef="0" pos="0"/>'
        "</ha:HWPApplicationSetting>"
    )
    manifest = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<odf:manifest xmlns:odf="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"/>'
    )
    return write_package({
        "mimetype": b"application/hwp+zip",
        "version.xml": version.encode(),
        "META-INF/container.xml": container.encode(),
        "META-INF/manifest.xml": manifest.encode(),
        "Contents/content.hpf": content_hpf.encode(),
        "Contents/header.xml": _header().encode(),
        "Contents/section0.xml": section.encode(),
        "settings.xml": settings.encode(),
        "Preview/PrvText.txt": f"{banner or ''}\r\n{title}".encode("utf-8"),
    })
