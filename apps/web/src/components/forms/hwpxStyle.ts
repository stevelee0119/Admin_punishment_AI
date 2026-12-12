/** 서식 직접 그리기 단위·글꼴 규칙 (백엔드 documents/layout.py와 같은 단위).
 * 1 HWPUNIT = 1/7200 inch → 96dpi 화면에서 px = HWPUNIT / 75. 글자 크기는 1/100 pt. */
export const HU_PER_PX = 75;
export const px = (hu: number) => hu / HU_PER_PX;

export type Run = { text: string; font: string; size: number; bold: boolean; italic: boolean; underline: boolean; color: string; spacing: number; ratio: number; ai?: boolean; flash?: boolean };
export type Para = {
  type: 'p'; align: string; margin: { left: number; right: number; indent: number; prev: number; next: number };
  line_spacing: { type: string; value: number }; runs: Run[]; lines: { start: number; vertsize: number; spacing: number }[] | null;
  /** 한글 줄 나눔 단위: true = 어절(KEEP_WORD, 한글 기본), false = 글자(BREAK_WORD) */
  keep_word?: boolean;
  page_break?: boolean;
};
export type Border = { type: string; width_mm: number; color: string };
export type Cell = {
  row: number; col: number; rowspan: number; colspan: number; width: number; height: number;
  margin: { left: number; right: number; top: number; bottom: number }; valign: string;
  border: Partial<Record<'left' | 'right' | 'top' | 'bottom', Border>>; fill: string | null; blocks: Block[];
  /** 채울 칸인데 값이 없어 비워 둔 칸(화면에서만 강조, 서식 파일에는 표시 없음) */
  blank?: boolean;
};
export type Table = { type: 'table'; width: number; cols: number[]; rows: number[]; cells: Cell[] };
export type Block = Para | Table;
export type Layout = { page: { width: number; height: number; margin: { left: number; right: number; top: number; bottom: number } }; fonts: string[]; blocks: Block[] };

const SERIF = ['휴먼명조', '한양신명조', '신명조', '명조', '바탕', '바탕체', 'HY신명조', '함초롬바탕'];
/** 원본 글꼴을 먼저 쓰고, 이 PC에 없으면 비슷한 계열의 Windows 기본 글꼴로 대체한다. */
export function fontStack(face: string): string {
  const fallback = SERIF.some((s) => face.includes(s.replace('체', ''))) || /명조|바탕/.test(face)
    ? '"Batang", "바탕", "Noto Serif KR", serif'
    : '"Dotum", "돋움", "Gulim", "굴림", "Malgun Gothic", "Noto Sans KR", sans-serif';
  return face ? `"${face}", ${fallback}` : fallback;
}

/** 글꼴이 이 PC에 있는지: 기준 글꼴과 너비가 달라지면 있는 것으로 본다(document.fonts.check는 시스템 글꼴을 판정하지 못함). */
export function missingFonts(fonts: string[]): string[] {
  try {
    const c = document.createElement('canvas').getContext('2d');
    if (!c) return [];
    const sample = '가나다라마바사 ABCabc 0123';
    const w = (f: string) => { c.font = `20px ${f}`; return c.measureText(sample).width; };
    return fonts.filter((f) => ['monospace', 'serif', 'sans-serif'].every((b) => w(`"${f}", ${b}`) === w(b)));
  } catch {
    return [];
  }
}

/**
 * 표 테두리. 굵기는 반올림하지 않고 mm 그대로 옮겨 굵은 선·가는 선의 차이를 지킨다(한글과 같은 위계).
 * 축소해 볼 때 가는 선이 사라지거나 들쭉날쭉하지 않게 화면에서 최소 1 기기 픽셀(--hx-hair, 배율·화면 배율로 계산)을 보장한다.
 */
export function borderCss(b?: Border): string {
  if (!b || b.type === 'NONE') return 'none';
  const w = (b.width_mm * 96) / 25.4;
  const style = b.type.startsWith('DOUBLE') ? 'double' : b.type.startsWith('DASH') || b.type === 'LONG_DASH' ? 'dashed' : b.type.startsWith('DOT') || b.type === 'CIRCLE' ? 'dotted' : 'solid';
  const min = style === 'double' ? 'calc(var(--hx-hair, 1px) * 3)' : 'var(--hx-hair, 1px)';
  return `max(${min}, ${w.toFixed(3)}px) ${style} ${b.color || '#000'}`;
}

export function alignCss(a: string): { textAlign: 'left' | 'right' | 'center' | 'justify'; textAlignLast?: 'justify' } {
  if (a === 'CENTER') return { textAlign: 'center' };
  if (a === 'RIGHT') return { textAlign: 'right' };
  if (a === 'DISTRIBUTE' || a === 'DISTRIBUTE_SPACE') return { textAlign: 'justify', textAlignLast: 'justify' };
  if (a === 'JUSTIFY') return { textAlign: 'justify' };
  return { textAlign: 'left' };
}

/** 문단에서 가장 많이 쓰인 장평(%). 한 줄 전체를 가로로 줄여 한글의 장평을 흉내 낸다. */
export function paraRatio(p: Para): number {
  const count = new Map<number, number>();
  for (const r of p.runs) count.set(r.ratio, (count.get(r.ratio) ?? 0) + r.text.length + 1);
  return [...count.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? 100;
}

/** 저장된 줄 나눔 위치(textpos)로 run들을 줄마다 잘라 낸다. */
export function sliceRuns(runs: Run[], start: number, end: number): Run[] {
  const out: Run[] = [];
  let pos = 0;
  for (const r of runs) {
    const a = Math.max(start, pos), b = Math.min(end, pos + r.text.length);
    if (a < b) out.push({ ...r, text: r.text.slice(a - pos, b - pos) });
    pos += r.text.length;
  }
  return out;
}

/** pt → px(96dpi). */
export const ptPx = (pt: number) => (pt * 96) / 72;

/**
 * 글자 너비 갈래: 'sp' 빈칸, 'half' 반각(라틴·숫자·기호), 'full' 전각(한글·한자·전각 기호).
 * 한글의 자간(%)은 글자 폭에 비례해 줄거나 늘어나므로(전각 1em, 반각·빈칸 0.5em 기준) 갈래마다 자간을 달리 준다.
 */
export type Seg = { kind: 'sp' | 'half' | 'full'; text: string };
export function segments(text: string): Seg[] {
  const out: Seg[] = [];
  for (const ch of text) {
    const cp = ch.codePointAt(0) ?? 0;
    const kind: Seg['kind'] = ch === ' ' || ch === ' ' ? 'sp' : cp >= 0x1100 && !(cp >= 0xff61 && cp <= 0xffdc) ? 'full' : 'half';
    const last = out[out.length - 1];
    if (last && last.kind === kind) last.text += ch;
    else out.push({ kind, text: ch });
  }
  return out;
}

const spaceCache = new Map<string, number | null>();
/** 이 글꼴에서 빈칸 한 개의 실제 너비(px). 잴 수 없으면 null(시험 환경 등). */
export function spaceWidth(stack: string, sizePx: number, bold: boolean): number | null {
  const key = `${bold ? 1 : 0}|${sizePx}|${stack}`;
  if (spaceCache.has(key)) return spaceCache.get(key)!;
  let w: number | null = null;
  try {
    const c = document.createElement('canvas').getContext('2d');
    if (c) {
      c.font = `${bold ? '700 ' : ''}${sizePx}px ${stack}`;
      w = c.measureText('  ').width - c.measureText(' ').width;
      if (!(w > 0)) w = null;
    }
  } catch {
    w = null;
  }
  spaceCache.set(key, w);
  return w;
}

/**
 * 한 글자 갈래의 글자 간격 CSS. 한글은 빈칸을 글자 크기의 절반(0.5em)으로 잡는다(대체 글꼴의 좁은 빈칸 때문에 '소    속 :'이 '소 속:'처럼 붙지 않게).
 * spacing은 한글 자간(%) → 전각은 spacing% × 1em, 반각·빈칸은 spacing% × 0.5em.
 */
export function segStyle(kind: Seg['kind'], spacing: number, sizePx: number, spaceW: number | null): { letterSpacing?: string; wordSpacing?: string } {
  const s = spacing / 100;
  if (kind === 'full') return s ? { letterSpacing: `${s}em` } : {};
  const ls = s ? { letterSpacing: `${s / 2}em` } : {};
  if (kind === 'half' || spaceW == null) return ls;
  const ws = sizePx * 0.5 - spaceW;
  return Math.abs(ws) > 0.01 ? { ...ls, wordSpacing: `${ws.toFixed(3)}px` } : ls;
}

/** 값을 쓴 문단(저장된 줄 나눔 없음)의 줄 높이(px): 한글 줄 간격 종류별. */
export function lineHeightPx(ls: { type: string; value: number }, maxSizePt: number): number {
  const size = ptPx(maxSizePt);
  if (ls.type === 'FIXED') return px(ls.value);
  if (ls.type === 'BETWEEN_LINES') return size + px(ls.value);
  if (ls.type === 'AT_LEAST') return Math.max(size * 1.0, px(ls.value));
  return (size * (ls.value || 160)) / 100;
}

/**
 * 저장된 줄 나눔대로 그린 줄이 대체 글꼴 때문에 칸·쪽 너비를 넘으면 그 줄만 가로로 줄여 맞춘다(서식 칸이 밀리거나 잘리지 않게).
 * 장평(ratio)도 여기서 함께 적용한다. 좌표계와 무관하게 비율·백분율만 쓴다(CSS zoom 안에서도 같게 동작).
 */
export function fitLines(root: HTMLElement | null) {
  if (!root) return;
  root.querySelectorAll<HTMLElement>('.hwpx-lc').forEach((lc) => {
    const line = lc.parentElement;
    if (!line) return;
    const ratio = Number(lc.dataset.ratio || '1') || 1;
    lc.style.transform = '';
    lc.style.marginRight = '';
    const natural = lc.offsetWidth;
    const box = line.clientWidth;
    if (!natural || !box) return;
    const indent = parseFloat(getComputedStyle(line).textIndent) || 0;
    const avail = Math.max(1, box - indent);
    const k = ratio * Math.min(1, avail / (natural * ratio));
    if (Math.abs(k - 1) < 0.001) return;
    lc.style.transform = `scaleX(${k})`;
    lc.style.marginRight = `${((natural * (k - 1)) / box) * 100}%`;
  });
}
