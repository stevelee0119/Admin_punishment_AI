/** 조문 본문을 국가법령정보센터처럼 보이도록 줄 단위로 나눈다(2026-12-02 사용자 요청).
 *  항(①②)은 새 줄, 호(1. 2.)·목(가. 나.)·세목(1) 2))은 들여쓰기, <개정 …>·[제목개정 …]은 작은 회색 글씨로 분리한다. */
export type LawLineKind = 'hang' | 'ho' | 'mok' | 'sub' | 'note' | 'text';
export type LawSeg = { t: string; amend?: boolean };
export type LawLine = { kind: LawLineKind; segs: LawSeg[] };

const CIRCLED = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳';
// 문장 끝(다.)이나 개정 표시(>) 뒤에 이어 붙은 항 번호는 새 줄로 나눈다
const HANG_SPLIT = new RegExp(`(?<=[.>\\]])\\s*(?=[${CIRCLED}])`);
const AMEND = /(<(?:개정|신설|전문개정|본조신설|제목개정|삭제|타법개정|일부개정)[^>]*>)/;
const NOTE_LINE = /^\[(?:본조신설|제목개정|전문개정|본조제목개정|종전|시행일|제\d+조[^\]]*이동)[^\]]*\]$/;

function segs(line: string): LawSeg[] {
  return line.split(AMEND).filter((x) => x !== '').map((t) => (AMEND.test(t) ? { t, amend: true } : { t }));
}

export function parseLawLines(text: string): LawLine[] {
  const out: LawLine[] = [];
  for (const raw of (text || '').split('\n')) {
    for (const piece of raw.split(HANG_SPLIT)) {
      const line = piece.trim();
      if (!line) continue;
      let kind: LawLineKind = 'text';
      if (NOTE_LINE.test(line)) kind = 'note';
      else if (CIRCLED.includes(line[0])) kind = 'hang';
      else if (/^\d+\.(?!\d)/.test(line)) kind = 'ho';
      else if (/^[가-하]\.\s?/.test(line)) kind = 'mok';
      else if (/^\d+\)/.test(line)) kind = 'sub';
      out.push({ kind, segs: segs(line) });
    }
  }
  return out;
}

/** 화면 표시용 자료 종류(백엔드 knowledge.kind_label과 같음): 공포된 법령·훈령은 종류 그대로, 편람·예규·통계는 '참고자료'. */
export function kindLabel(kind?: string | null): string {
  if (/참고|통계/.test(kind || '')) return '참고자료';
  return (kind || '').replace(/\s*\(.*\)\s*$/, '').trim() || '원문';
}

/** 서식·별표 번호 표시: '별지제1호서식' → '별지 제1호서식', '1의2' → '별표 1의2' */
export function attachmentName(kind: string, number: string): string {
  const n = number.replace(/^(별지|별표)/, '').replace(/^제|호서식$|호$/g, '');
  if (kind === '별표') return `별표 ${n}`;
  const [main, sub] = n.split('의');
  return `별지 제${main}호${sub ? `의${sub}` : ''}서식`;
}

/** 번호 순서(1, 1의2, 2, …, 10) 정렬 열쇠 */
export function attachmentOrder(number: string): number {
  const m = number.match(/(\d+)(?:호)?(?:의(\d+))?/);
  return m ? Number(m[1]) * 100 + Number(m[2] || 0) : 99999;
}
