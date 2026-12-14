/** 1단계 마무리 문장 정리 팝업(2026-12-12): 정리하는 동안 가운데 팝업과 진행 막대, 끝나면 100%를 잠깐 보인 뒤 저절로 닫힌다. */
import { afterEach, beforeAll, expect, test, vi } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { PolishProgress, estimatedPercent } from './PolishProgress';

beforeAll(() => { (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true; });
afterEach(() => { document.body.innerHTML = ''; vi.useRealTimers(); });

test('예상 진행률은 0에서 시작해 늘어나되 끝났다는 응답 전에는 95%를 넘지 않는다', () => {
  expect(estimatedPercent(0, 2)).toBe(0);
  expect(estimatedPercent(6, 2)).toBeGreaterThan(estimatedPercent(3, 2));
  expect(estimatedPercent(10_000, 2)).toBeLessThanOrEqual(95);
  expect(estimatedPercent(6, 1)).toBeGreaterThan(estimatedPercent(6, 4));  // 문장이 많으면 더 천천히
});

test('정리 중에는 팝업과 진행 막대를 보이고, 끝나면 완료를 보인 뒤 저절로 닫힌다', () => {
  vi.useFakeTimers();
  const el = document.createElement('div'); document.body.appendChild(el);
  const root = createRoot(el);
  act(() => root.render(<PolishProgress active={false} count={2} />));
  expect(el.querySelector('[role="alertdialog"]')).toBeNull();

  act(() => root.render(<PolishProgress active count={2} />));
  expect(el.textContent).toContain('AI가 징계혐의사실 문장을 정리하고 있어요');
  expect(el.textContent).toContain('문장 2개');
  act(() => { vi.advanceTimersByTime(4000); });
  const now = Number(el.querySelector('[role="progressbar"]')?.getAttribute('aria-valuenow'));
  expect(now).toBeGreaterThan(0);
  expect(now).toBeLessThan(100);

  act(() => root.render(<PolishProgress active={false} count={2} />));
  expect(el.textContent).toContain('문장 정리가 끝났어요');
  expect(el.querySelector('[role="progressbar"]')?.getAttribute('aria-valuenow')).toBe('100');
  act(() => { vi.advanceTimersByTime(1500); });
  expect(el.querySelector('[role="alertdialog"]')).toBeNull();
  act(() => root.unmount());
});

test('고칠 곳이 없으면 같은 팝업이 엄지 든 캐릭터 화면으로 바뀌어 3초 보이고 저절로 닫힌다(2026-12-14)', () => {
  vi.useFakeTimers();
  const el = document.createElement('div'); document.body.appendChild(el);
  const root = createRoot(el);
  act(() => root.render(<PolishProgress active count={3} />));
  act(() => root.render(<PolishProgress active={false} count={1} result="perfect" />));
  expect(el.textContent).toContain('수정할 게 없네요~!');
  expect(el.textContent).toContain('완벽하십니다');
  expect(el.textContent).toContain('문장 3개 확인');  // 정리하던 때의 문장 수
  expect(el.querySelector('[role="progressbar"]')).toBeNull();
  act(() => { vi.advanceTimersByTime(2000); });
  expect(el.textContent).toContain('수정할 게 없네요~!');  // 1.2초 완료 화면보다 오래
  act(() => { vi.advanceTimersByTime(1100); });
  expect(el.querySelector('[role="alertdialog"]')).toBeNull();
  act(() => root.unmount());
});

test('캐릭터 화면은 바로 닫기·Esc로 닫고, 고친 곳이 있거나 그대로 둔 경우에는 캐릭터를 보이지 않는다', () => {
  vi.useFakeTimers();
  const el = document.createElement('div'); document.body.appendChild(el);
  const root = createRoot(el);
  act(() => root.render(<PolishProgress active count={2} />));
  act(() => root.render(<PolishProgress active={false} count={2} result="perfect" />));
  act(() => { (el.querySelector('.pp-cdt button') as HTMLButtonElement).click(); });
  expect(el.querySelector('[role="alertdialog"]')).toBeNull();

  act(() => root.render(<PolishProgress active count={2} />));
  act(() => root.render(<PolishProgress active={false} count={2} result="perfect" />));
  act(() => { window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })); });
  expect(el.querySelector('[role="alertdialog"]')).toBeNull();

  for (const [result, text] of [['changed', '노란 표시'], ['kept', '처음 문장을 그대로']] as const) {
    act(() => root.render(<PolishProgress active count={2} />));
    act(() => root.render(<PolishProgress active={false} count={2} result={result} />));
    expect(el.textContent).not.toContain('수정할 게 없네요');
    expect(el.textContent).toContain(text);
    act(() => { vi.advanceTimersByTime(1500); });
    expect(el.querySelector('[role="alertdialog"]')).toBeNull();
  }
  act(() => root.unmount());
});
