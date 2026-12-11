import { describe, expect, it } from 'vitest';
import { ARCS, BASE, arcShapes } from './deadlineArcs';

const X = { referral: 10, attend: 110, notice: 210, victim: 310, hearing: 410, action: 510 };

describe('기간 아치', () => {
  it('사용자 지정 네 기간과 조문', () => {
    expect(ARCS.map((a) => [a.from, a.to, a.label, a.law])).toEqual([
      ['referral', 'hearing', '30일 이내', '훈령 제38조①'],
      ['attend', 'hearing', '3일 전 도달', '훈령 제25조①'],
      ['victim', 'hearing', '3일 전 안내', '훈령 제27조①'],
      ['hearing', 'action', '최장 25일', '훈령 제39조·제44조①'],
    ]);
    // 거꾸로 세는 기한(개최일 3일 전)만 점선
    expect(ARCS.filter((a) => a.backward).map((a) => a.key)).toEqual(['s3', 's3v']);
  });

  it('칸 위치로 호를 잇고 이름표는 호 위에 놓는다', () => {
    const shapes = arcShapes(X);
    expect(shapes).toHaveLength(4);
    const s30 = shapes[0];
    expect([s30.x0, s30.x1]).toEqual([13, 413]);
    expect(s30.d).toBe(`M13 ${BASE} Q213 ${BASE - 140} 413 ${BASE}`);
    expect(s30.tagX).toBeCloseTo(133);
    expect(s30.tagY).toBeCloseTo(BASE - 140 * 0.42);
    const s3v = shapes[2];
    expect(s3v.tagY).toBeCloseTo(BASE - 22);  // 가운데 = 꼭대기
  });

  it('칸이 없으면 그 호는 그리지 않는다', () => {
    const { victim: _v, ...rest } = X;
    expect(arcShapes(rest).map((s) => s.spec.key)).toEqual(['s30', 's3', 's25']);
  });
});
