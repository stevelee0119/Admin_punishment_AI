/** 다른 메뉴에서 '현재 사건'으로 돌아올 때 마지막으로 본 단계로(2026-12-12 사용자 요청: 예전에는 늘 1단계). */
import { expect, test } from 'vitest';
import { useUi } from './store';

test('사건에서 본 단계를 기억하고, 다른 사건으로 가면 그 사건의 단계로 바뀐다', () => {
  useUi.getState().setLastCase('case-a', 4);
  expect(useUi.getState()).toMatchObject({ lastCaseId: 'case-a', lastStep: 4 });
  useUi.getState().setLastCase('case-a', 6);
  expect(useUi.getState().lastStep).toBe(6);
  useUi.getState().setLastCase('case-b');
  expect(useUi.getState()).toMatchObject({ lastCaseId: 'case-b', lastStep: 1 });
});
