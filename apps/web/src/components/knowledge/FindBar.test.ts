import { describe, expect, it } from 'vitest';
import { findRanges } from './FindBar';

describe('본문 찾기 findRanges', () => {
  it('여러 문단에서 대소문자 무시하고 모두 찾는다', () => {
    const root = document.createElement('div');
    root.innerHTML = '<p>징계위원회에 징계의결</p><p>Abc abc</p>';
    expect(findRanges(root, '징계').length).toBe(2);
    expect(findRanges(root, 'ABC').length).toBe(2);
    expect(findRanges(root, '  ').length).toBe(0);
  });
});
