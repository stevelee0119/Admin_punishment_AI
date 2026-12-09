"""교재 변환·검색 시험용 가상 HWPX(가상 내용, 실제 교재 아님)."""
from __future__ import annotations

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

NS = ('xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
      'xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section"')


def header(outline: bool) -> str:
    paras = ['<hh:paraPr id="0"><hh:heading type="NONE" idRef="0" level="0"/></hh:paraPr>']
    for lv in range(3):
        kind = "OUTLINE" if outline else "NONE"
        paras.append(f'<hh:paraPr id="{lv + 1}"><hh:heading type="{kind}" idRef="0" level="{lv}"/></hh:paraPr>')
    chars = ('<hh:charPr id="0" height="1000"/><hh:charPr id="1" height="1400"><hh:bold/></hh:charPr>'
             '<hh:charPr id="2" height="1000"><hh:bold/></hh:charPr>')
    return f'<?xml version="1.0" encoding="UTF-8"?><hh:head {NS}><hh:refList>{"".join(paras)}{chars}</hh:refList></hh:head>'


def p(text: str, para: int = 0, char: int = 0, v: int = 0, brk: bool = False, extra: str = "") -> str:
    return (f'<hp:p paraPrIDRef="{para}" styleIDRef="0" pageBreak="{1 if brk else 0}"><hp:run charPrIDRef="{char}">'
            f'<hp:t>{escape(text)}</hp:t>{extra}</hp:run>'
            f'<hp:linesegarray><hp:lineseg textpos="0" vertpos="{v}"/></hp:linesegarray></hp:p>')


def table(rows: list[list[str]]) -> str:
    trs = "".join("<hp:tr>" + "".join(f'<hp:tc><hp:subList><hp:p><hp:run><hp:t>{escape(c)}</hp:t></hp:run></hp:p></hp:subList></hp:tc>'
                                      for c in r) + "</hp:tr>" for r in rows)
    return f"<hp:tbl>{trs}</hp:tbl>"


def footnote(text: str) -> str:
    return f'<hp:ctrl><hp:footNote><hp:subList><hp:p><hp:run><hp:t>{escape(text)}</hp:t></hp:run></hp:p></hp:subList></hp:footNote></hp:ctrl>'


def page_header(text: str) -> str:
    return f'<hp:ctrl><hp:header><hp:subList><hp:p><hp:run><hp:t>{escape(text)}</hp:t></hp:run></hp:p></hp:subList></hp:header></hp:ctrl>'


def box(text: str) -> str:
    return f'<hp:rect><hp:drawText><hp:subList><hp:p><hp:run><hp:t>{escape(text)}</hp:t></hp:run></hp:p></hp:subList></hp:drawText></hp:rect>'


def write(path: Path, body: list[str], outline: bool = False) -> Path:
    sec = f'<?xml version="1.0" encoding="UTF-8"?><hs:sec {NS}>{"".join(body)}</hs:sec>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/header.xml", header(outline))
        z.writestr("Contents/section0.xml", sec)
    return path


def sample(path: Path, outline: bool = False) -> Path:
    """번호 꼴 제목(굵고 큰 글자) 교재. outline=True면 같은 내용을 개요 문단으로."""
    H = (lambda t, lv, **kw: p(t, para=lv + 1, char=0, **kw)) if outline else (lambda t, lv, **kw: p(t, char=1, **kw))
    body = [
        p("차 례", char=1),
        p("제1장 징계의 개시 ·········· 3"),
        p("제2장 징계위원회\t15"),
        H("제1장 징계의 개시", 0, v=0, brk=True, extra=page_header("징계업무 보충교재")),
        H("1. 징계사유의 발견", 1, v=1000),
        p("징계권자는 소속 군인의 비행사실을 알게 된 때에는 지체 없이 조사를 시작한다.", v=2000),
        p("1. 조사 담당자를 지정한다.", v=3000),  # 본문 목록(굵지 않음) — 제목이 아니다
        p("가. 진술서를 받는다.", v=4000),
        H("2. 징계시효의 계산", 1, v=5000),
        p("징계시효는 군인사법 제60조의3에 따라 징계 사유가 발생한 날부터 센다." , v=6000, extra=footnote("금품 수수는 5년이다.")),
        p("", v=7000, extra=table([["구분", "시효"], ["일반 비위", "3년"], ["금품·향응 수수", "5년"]])),
        H("제2장 징계위원회", 0, v=0),  # 줄 위치가 다시 0 → 새 쪽
        H("1. 위원회의 구성", 1, v=1000),
        p("위원회는 위원장 1명을 포함하여 3명 이상 7명 이하의 위원으로 구성한다.", v=2000, extra=box("실무 참고: 위원은 심의대상자보다 선임이어야 한다.")),
        H("가. 제척과 기피", 2, v=3000),
        p("피해자와 친족 관계에 있는 위원은 그 사건의 심의에서 제척된다. 군인 징계령 제5조를 확인한다.", v=4000),
    ]
    return write(path, body, outline)
