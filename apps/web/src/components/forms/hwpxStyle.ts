/** 서식 직접 그리기 단위·글꼴 규칙 (백엔드 documents/layout.py와 같은 단위).
 * 1 HWPUNIT = 1/7200 inch → 96dpi 화면에서 px = HWPUNIT / 75. 글자 크기는 1/100 pt. */
export const HU_PER_PX = 75;
export const px = (hu: number) => hu / HU_PER_PX;

export type Run = { text: string; font: string; size: number; bold: boolean; italic: boolean; underline: boolean; color: string; spacing: number; ratio: number };
export type Para = {
  type: 'p'; align: string; margin: { left: number; right: number; indent: number; prev: number; next: number };
  line_spacing: { type: string; value: number }; runs: Run[]; lines: { start: number; vertsize: number; spacing: number }[] | null;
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

export function borderCss(b?: Border): string {
  if (!b || b.type === 'NONE') return 'none';
  const w = Math.max(1, Math.round((b.width_mm * 96) / 25.4));
  const style = b.type.startsWith('DOUBLE') ? 'double' : b.type.startsWith('DASH') || b.type === 'LONG_DASH' ? 'dashed' : b.type.startsWith('DOT') || b.type === 'CIRCLE' ? 'dotted' : 'solid';
  return `${style === 'double' ? Math.max(3, w) : w}px ${style} ${b.color || '#000'}`;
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
