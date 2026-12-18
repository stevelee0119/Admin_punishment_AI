import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { ErrorBoundary } from './ErrorBoundary';
import { errorFacts } from '../lib/clientError';

const invoke = vi.fn(async (..._a: unknown[]) => ({ status: 200, body: { data: {} } }));
let broken = true;
function Page() {
  if (broken) throw new TypeError('김가상 상병의 혐의사실');
  return <p>정상 화면</p>;
}
beforeEach(() => { broken = true; invoke.mockClear(); (window as any).da = { invoke }; vi.spyOn(console, 'error').mockImplementation(() => {}); });
afterEach(() => { cleanup(); delete (window as any).da; vi.restoreAllMocks(); });

test('오류가 나면 빈 화면 대신 안내를 보이고 다시 시도할 수 있다', () => {
  render(<ErrorBoundary><Page /></ErrorBoundary>);
  expect(screen.getByRole('alert').textContent).toContain('저장된 사건 내용은 그대로');
  broken = false;
  fireEvent.click(screen.getByText('다시 시도'));
  expect(screen.getByText('정상 화면')).toBeTruthy();
});

test('다른 메뉴로 옮기면 오류 화면이 걷힌다', () => {
  const r = render(<ErrorBoundary resetKey="/cases"><Page /></ErrorBoundary>);
  broken = false;
  r.rerender(<ErrorBoundary resetKey="/settings"><Page /></ErrorBoundary>);
  expect(screen.getByText('정상 화면')).toBeTruthy();
});

test('기록에는 종류와 위치만 보내고 오류 문장은 보내지 않는다', () => {
  render(<ErrorBoundary><Page /></ErrorBoundary>);
  const sent = invoke.mock.calls.filter((c) => c[0] === 'system.clientError');
  expect(sent.length).toBe(1);
  expect(JSON.stringify(sent)).not.toContain('가상');
  expect((sent[0][1] as any).body.name).toBe('TypeError');
});

test('errorFacts: 파일 이름·줄·칸만 뽑는다', () => {
  const e = new Error('이가상\n    at 비밀 내용');
  e.stack = 'Error: 이가상\n    at 비밀 내용\n    at Page (app://bundle/assets/index-Ab1_.js:10:2345)\n    at app://bundle/assets/index-Ab1_.js?v=1:7:8';
  expect(errorFacts(e)).toEqual({ name: 'Error', where: ['index-Ab1_.js:10:2345', 'index-Ab1_.js:7:8'] });
  expect(errorFacts('글')).toEqual({ name: 'Unknown', where: [] });
});
