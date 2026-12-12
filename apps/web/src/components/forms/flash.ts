/**
 * 우측 초안의 '바뀐 글자' 강조(2026-12-12 사용자 점검: 한글에서 고쳐 저장한 뒤 강조가 정확하지 않고 10초가 유지되지 않음).
 *
 * 예전에는 글자 묶음(run) 단위로 '전에 없던 묶음'을 찾아 그 묶음이 든 조각을 칠했다. 그래서
 *  - 한 낱말만 고쳐도 문단 전체가 칠해지고, 한글이 저장한 파일은 묶음을 다르게 나눠 고치지 않은 곳까지 칠해졌으며,
 *  - 여러 줄 문단은 줄마다 잘린 조각이 묶음 전체를 담지 못해 칠해지지 않았고,
 *  - 같은 내용으로 다시 불러오기만 해도 강조가 바로 지워졌다.
 * 이제는 문단 글 단위로 견주어 바뀐 글자 범위만 칠하고(앞뒤 같은 글자를 뺀 가운데), 범위는 글자 묶음을 나눠 표시한다.
 * 강조는 문단마다 처음 보인 때부터 10초 유지되며, 바뀐 것이 없는 다시 불러오기는 강조를 지우지 않는다.
 */
import type { Block, Run } from './hwpxStyle';

export type Span = [number, number];

const paraText = (runs: Run[]) => runs.map((r) => r.text).join('');

/** 문단 글을 문서 순서대로(표 칸 안 문단 포함). 공백뿐인 문단은 뺀다. */
export function paraTexts(blocks: Block[], out: string[] = []): string[] {
  for (const b of blocks) {
    if (b.type === 'p') { const t = paraText(b.runs); if (t.trim()) out.push(t); }
    else b.cells.forEach((c) => paraTexts(c.blocks, out));
  }
  return out;
}

const isSpace = (ch: string | undefined) => ch === undefined || /\s/.test(ch);

/** 두 글의 같은 앞머리·같은 끝을 뺀 가운데(새 글 기준). 글자를 지우기만 했으면 그 자리의 어절을 칠한다. */
export function diffSpan(old: string, now: string): Span | null {
  const max = Math.min(old.length, now.length);
  let p = 0;
  while (p < max && old[p] === now[p]) p++;
  let s = 0;
  while (s < max - p && old[old.length - 1 - s] === now[now.length - 1 - s]) s++;
  let a = p, b = now.length - s;
  if (a >= b) {  // 지우기만 함: 지운 자리 앞뒤 어절
    if (old === now) return null;
    while (a > 0 && !isSpace(now[a - 1])) a--;
    while (b < now.length && !isSpace(now[b])) b++;
    if (a >= b) return null;
  }
  // 앞뒤 공백은 칠하지 않는다
  while (a < b && /\s/.test(now[a])) a++;
  while (b > a && /\s/.test(now[b - 1])) b--;
  return a < b ? [a, b] : null;
}

const common = (x: string, y: string) => {
  const m = Math.min(x.length, y.length);
  let p = 0; while (p < m && x[p] === y[p]) p++;
  let s = 0; while (s < m - p && x[x.length - 1 - s] === y[y.length - 1 - s]) s++;
  return p + s;
};

/**
 * 새 문단마다 바뀐 범위. 전에도 똑같이 있던 문단(개수까지)은 건너뛰고, 새 문단은 같은 글이 없어진 옛 문단 중
 * 앞뒤가 가장 많이 같은 것과 견준다. 견줄 문단이 마땅치 않으면(같은 글자가 짧은 쪽의 30% 미만) 문단 전체.
 */
export function changedSpans(oldParas: string[], newParas: string[]): Map<string, Span[]> {
  const left = new Map<string, number>();
  for (const t of oldParas) left.set(t, (left.get(t) ?? 0) + 1);
  const fresh: string[] = [];
  for (const t of newParas) {
    const n = left.get(t) ?? 0;
    if (n > 0) left.set(t, n - 1); else fresh.push(t);
  }
  const gone: string[] = [];
  for (const [t, n] of left) for (let i = 0; i < n; i++) gone.push(t);
  const out = new Map<string, Span[]>();
  for (const t of fresh) {
    let best = -1, score = 0;
    gone.forEach((g, i) => { const c = common(g, t); if (c > score) { score = c; best = i; } });
    let span: Span | null;
    if (best >= 0 && score >= 0.3 * Math.min(gone[best].length, t.length)) {
      span = diffSpan(gone[best], t);
      gone.splice(best, 1);
    } else {
      span = diffSpan('', t);
    }
    if (span) out.set(t, [...(out.get(t) ?? []), span]);
  }
  return out;
}

/** 글자 묶음을 범위 경계에서 나누고 범위 안 조각에 flash 표시를 단다. */
export function splitRuns(runs: Run[], spans: Span[]): Run[] {
  if (!spans.length) return runs;
  const cuts = new Set<number>();
  spans.forEach(([a, b]) => { cuts.add(a); cuts.add(b); });
  const out: Run[] = [];
  let pos = 0;
  for (const r of runs) {
    const end = pos + r.text.length;
    const inner = [...cuts].filter((c) => c > pos && c < end).sort((x, y) => x - y);
    let from = pos;
    for (const c of [...inner, end]) {
      if (c > from) {
        const on = spans.some(([a, b]) => from >= a && c <= b);
        out.push({ ...r, text: r.text.slice(from - pos, c - pos), ...(on ? { flash: true } : {}) });
      }
      from = c;
    }
    pos = end;
  }
  return out;
}

/** 배치에 강조를 입힌 사본(문단 글이 표에 있는 문단만 바꿈). */
export function withFlash(blocks: Block[], spans: Map<string, Span[]>): Block[] {
  if (!spans.size) return blocks;
  return blocks.map((b) => {
    if (b.type === 'p') {
      const s = spans.get(paraText(b.runs));
      return s ? { ...b, runs: splitRuns(b.runs, s) } : b;
    }
    return { ...b, cells: b.cells.map((c) => ({ ...c, blocks: withFlash(c.blocks, spans) })) };
  });
}

export type Flashes = Map<string, { spans: Span[]; until: number }>;

/**
 * 새 배치를 받았을 때의 강조 상태. 바뀐 문단은 지금부터 ms 동안, 전에 칠한 문단은 남은 시간까지(글이 그대로 있을 때만).
 * 바뀐 것이 없는 다시 불러오기(한글 반영 뒤 판 번호만 오른 경우 등)는 강조를 지우지 않는다.
 */
export function nextFlashes(old: Flashes, prevParas: string[], nowParas: string[], t: number, ms: number): Flashes {
  const fresh = changedSpans(prevParas, nowParas);
  const still = new Set(nowParas);
  const m: Flashes = new Map();
  for (const [k, v] of old) if (v.until > t && still.has(k)) m.set(k, v);
  for (const [k, spans] of fresh) m.set(k, { spans, until: t + ms });
  return m;
}
