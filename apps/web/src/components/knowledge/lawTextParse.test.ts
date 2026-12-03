import { describe, expect, it } from 'vitest';
import { attachmentName, attachmentOrder, kindLabel, parseLawLines } from './lawTextParse';

describe('parseLawLines', () => {
  it('항·호·목을 나누고 개정 표시를 떼어 낸다', () => {
    const lines = parseLawLines('① 징계권자는 다음 각 호에 따른다. <개정 2024. 7. 2.>\n1. 첫째\n가. 장교: 표창\n1) 가목에 따른 표창\n②징계권자는 감경할 수 없다.\n[제목개정 2014. 12. 9.]');
    expect(lines.map((l) => l.kind)).toEqual(['hang', 'ho', 'mok', 'sub', 'hang', 'note']);
    expect(lines[0].segs).toEqual([{ t: '① 징계권자는 다음 각 호에 따른다. ' }, { t: '<개정 2024. 7. 2.>', amend: true }]);
  });
  it('한 줄에 이어 붙은 항도 새 줄로 나눈다', () => {
    expect(parseLawLines('① 가는 한다. ② 나는 한다.').map((l) => l.kind)).toEqual(['hang', 'hang']);
  });
  it('본문 속 숫자(제2조제1항, 3.5)는 호로 보지 않는다', () => {
    expect(parseLawLines('3.5배로 한다.')[0].kind).toBe('text');
  });
});

describe('labels', () => {
  it('공포된 법령은 종류, 참고 자료는 참고자료', () => {
    expect(kindLabel('국방부훈령(행정규칙)')).toBe('국방부훈령');
    expect(kindLabel('대통령령')).toBe('대통령령');
    expect(kindLabel('참고자료(국가공무원 대상·법적 효력 없음)')).toBe('참고자료');
    expect(kindLabel('인사혁신처예규(국가공무원 대상·참고)')).toBe('참고자료');
  });
  it('서식·별표 번호', () => {
    expect(attachmentName('별지', '제1호서식')).toBe('별지 제1호서식');
    expect(attachmentName('별지', '16의2')).toBe('별지 제16호의2서식');
    expect(attachmentName('별표', '1의2')).toBe('별표 1의2');
    expect(['10', '2', '1의2', '1'].sort((a, b) => attachmentOrder(a) - attachmentOrder(b))).toEqual(['1', '1의2', '2', '10']);
  });
});
