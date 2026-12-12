import { describe, expect, it } from 'vitest';
import { formatVersion } from './version';

describe('버전 표시', () => {
  it('설치본 태그는 pilot 번호를 세 자리로', () => {
    expect(formatVersion('v0.1.0-pilot.284', '0.1.0', '2026-12-12')).toBe('v.0.1.0 pilot284(2026.12.12.)');
    expect(formatVersion('v0.1.0-pilot.7', '0.1.0', '2026-01-05')).toBe('v.0.1.0 pilot007(2026.01.05.)');
  });
  it('태그가 없으면 패키지 버전과 pilot000', () => {
    expect(formatVersion('', '0.1.0', '2026-12-12')).toBe('v.0.1.0 pilot000(2026.12.12.)');
  });
  it('정식 태그(v0.2.0)는 pilot000', () => {
    expect(formatVersion('v0.2.0', '0.1.0', '2026-12-12')).toBe('v.0.2.0 pilot000(2026.12.12.)');
  });
});
