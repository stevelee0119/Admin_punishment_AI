import { describe, expect, it } from 'vitest';
import { appVersion, formatVersion } from './version';

describe('버전 표시', () => {
  it('버전과 빌드 날짜를 함께 보인다', () => {
    expect(formatVersion('0.1.530', '2027-01-10')).toBe('v.0.1.530(2027.01.10.)');
  });
  it('빌드가 넣은 값으로 보인다', () => {
    expect(appVersion()).toMatch(/^v\.\d+\.\d+\.\d+\(\d{4}\.\d{2}\.\d{2}\.\)$/);
  });
});
