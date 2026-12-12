/** 바뀐 글자 강조(2026-12-12 사용자 점검: 한글에서 고쳐 저장한 뒤 강조가 정확하지 않음). */
import { expect, test } from 'vitest';
import { changedSpans, diffSpan, nextFlashes, paraTexts, splitRuns, withFlash } from './flash';
import type { Block, Run } from './hwpxStyle';

const run = (text: string, extra: Partial<Run> = {}): Run => ({ text, font: '맑은 고딕', size: 1000, bold: false, italic: false, underline: false, color: '#000', spacing: 0, ratio: 100, ...extra });
const para = (...runs: Run[]): Block => ({ type: 'p', align: 'LEFT', margin: { left: 0, right: 0, indent: 0, prev: 0, next: 0 }, line_spacing: { type: 'PERCENT', value: 160 }, runs, lines: null } as Block);
const flashed = (b: Block) => (b.type === 'p' ? b.runs.filter((r) => r.flash).map((r) => r.text).join('|') : '');

const OLD = '그럼에도 불구하고 징계혐의자는 2026. 11. 3. 21:30경 2생활관에서 점호 준비가 늦었다는 이유로 피해자 A(후임 일병)에게 소리를 질러 폭언하였다.';
const NEW = OLD.replace('소리를 질러 폭언하였다', '큰 소리로 욕설을 하였다');

test('긴 문단에서 고친 낱말 부근만 칠한다(문단 전체가 아니다)', () => {
  const s = changedSpans([OLD], [NEW]).get(NEW)!;
  expect(s).toHaveLength(1);
  const [a, b] = s[0];
  expect(NEW.slice(a, b)).toBe('큰 소리로 욕설을');
  expect(b - a).toBeLessThan(NEW.length / 4);
});

test('한글이 글자 묶음을 다르게 나눠 저장해도 고치지 않은 문단은 칠하지 않는다', () => {
  const before = [para(run('징계혐의사실', { bold: true })), para(run(OLD))];
  const after = [para(run('징계', { bold: true }), run('혐의사실', { bold: true })), para(run(NEW.slice(0, 40)), run(NEW.slice(40)))];
  const out = withFlash(after, changedSpans(paraTexts(before), paraTexts(after)));
  expect(flashed(out[0])).toBe('');
  expect(flashed(out[1]).replace(/\|/g, '')).toBe('큰 소리로 욕설을');
});

test('여러 줄로 나뉘어 그려져도 범위가 글자 묶음에 표시되어 줄 조각마다 칠해진다', () => {
  const runs = splitRuns([run(NEW)], changedSpans([OLD], [NEW]).get(NEW)!);
  expect(runs.filter((r) => r.flash).map((r) => r.text).join('')).toBe('큰 소리로 욕설을');
  expect(runs.map((r) => r.text).join('')).toBe(NEW);  // 글자는 그대로
});

test('글자를 지우기만 하면 그 자리의 어절을 칠하고, 같은 글은 칠하지 않는다', () => {
  expect(diffSpan('피해자 A에게 크게 소리를 질렀다', '피해자 A에게 소리를 질렀다')).toEqual([8, 11]);  // 지운 '크게 ' 자리 뒤 어절 '소리를'
  expect(diffSpan('같은 글', '같은 글')).toBeNull();
});

test('새로 생긴 문단(견줄 옛 문단이 없음)은 문단 전체, 그대로인 문단은 칠하지 않는다', () => {
  const m = changedSpans(['가. 첫째 항'], ['가. 첫째 항', '나. 한글에서 새로 넣은 문단']);
  expect(m.has('가. 첫째 항')).toBe(false);
  expect(m.get('나. 한글에서 새로 넣은 문단')).toEqual([[0, '나. 한글에서 새로 넣은 문단'.length]]);
});

test('표 칸 안 문단도 견준다', () => {
  const cell = (b: Block[]) => ({ blocks: b });
  const table = (b: Block[]) => ({ type: 'table', cells: [cell(b)] } as unknown as Block);
  const out = withFlash([table([para(run('홍길동'))])], changedSpans(paraTexts([table([para(run('김가상'))])]), ['홍길동']));
  expect(((out[0] as unknown as { cells: { blocks: Block[] }[] }).cells[0].blocks[0] as { runs: Run[] }).runs[0].flash).toBe(true);
});

test('10초 유지: 바뀐 것이 없는 다시 불러오기는 강조를 지우지 않고, 10초가 지나면 사라진다', () => {
  const t0 = 1_000_000;
  let f = nextFlashes(new Map(), [OLD], [NEW], t0, 10_000);  // 한글 반영 → 새 초안
  expect(f.get(NEW)?.until).toBe(t0 + 10_000);
  f = nextFlashes(f, [NEW], [NEW], t0 + 1_500, 10_000);  // 판 번호만 올라 같은 초안을 다시 불러옴(예전에는 여기서 지워짐)
  expect(f.has(NEW)).toBe(true);
  f = nextFlashes(f, [NEW], [NEW], t0 + 9_900, 10_000);
  expect(f.has(NEW)).toBe(true);
  f = nextFlashes(f, [NEW], [NEW], t0 + 10_001, 10_000);
  expect(f.has(NEW)).toBe(false);
});

test('강조 중에 같은 문단을 다시 고치면 그때부터 다시 10초', () => {
  const t0 = 2_000_000;
  const NEWER = NEW.replace('큰 소리로', '아주 큰 소리로');
  let f = nextFlashes(new Map(), [OLD], [NEW], t0, 10_000);
  f = nextFlashes(f, [NEW], [NEWER], t0 + 5_000, 10_000);
  expect(f.has(NEW)).toBe(false);
  expect(f.get(NEWER)?.until).toBe(t0 + 15_000);
});
