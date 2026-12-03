import { describe, expect, it } from 'vitest';
import { lineHeightPx, ptPx, segments, segStyle, sliceRuns, type Run } from './hwpxStyle';

describe('segments', () => {
  it('빈칸·반각·전각으로 나눈다(서식의 칸 맞춤 빈칸을 한 덩어리로 유지)', () => {
    expect(segments('소    속 : 25-1')).toEqual([
      { kind: 'full', text: '소' }, { kind: 'sp', text: '    ' }, { kind: 'full', text: '속' }, { kind: 'sp', text: ' ' },
      { kind: 'half', text: ':' }, { kind: 'sp', text: ' ' }, { kind: 'half', text: '25-1' },
    ]);
  });
});

describe('segStyle', () => {
  it('자간은 글자 폭에 비례한다: 전각 1em, 반각 0.5em 기준', () => {
    expect(segStyle('full', -15, 16, null)).toEqual({ letterSpacing: '-0.15em' });
    expect(segStyle('half', -15, 16, null)).toEqual({ letterSpacing: '-0.075em' });
  });
  it('빈칸은 글자 크기의 절반이 되도록 글꼴의 실제 빈칸 너비를 보정한다', () => {
    // 16px 글자, 글꼴 빈칸 4px → 8px이 되도록 +4px
    expect(segStyle('sp', 0, 16, 4)).toEqual({ wordSpacing: '4.000px' });
    // 자간이 있어도 빈칸 너비 보정량은 같다(자간은 letterSpacing으로 0.5em 기준만큼)
    expect(segStyle('sp', -20, 16, 4)).toEqual({ letterSpacing: '-0.1em', wordSpacing: '4.000px' });
    expect(segStyle('sp', 0, 16, null)).toEqual({});
  });
});

describe('lineHeightPx', () => {
  it('한글 줄 간격 종류별 줄 높이', () => {
    expect(lineHeightPx({ type: 'PERCENT', value: 160 }, 12)).toBeCloseTo(ptPx(12) * 1.6);
    expect(lineHeightPx({ type: 'FIXED', value: 1500 }, 12)).toBe(20);
    expect(lineHeightPx({ type: 'BETWEEN_LINES', value: 750 }, 12)).toBeCloseTo(ptPx(12) + 10);
  });
});

describe('sliceRuns', () => {
  it('저장된 줄 나눔 위치로 글자 묶음을 자른다', () => {
    const base = { font: '바탕', size: 1200, bold: false, italic: false, underline: false, color: '#000', spacing: 0, ratio: 100 };
    const runs: Run[] = [{ ...base, text: '가나다' }, { ...base, text: '라마' }];
    expect(sliceRuns(runs, 2, 4).map((r) => r.text)).toEqual(['다', '라']);
  });
});
