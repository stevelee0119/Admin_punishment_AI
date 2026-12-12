/** 우측 초안: 값이 바뀌면 바뀐 글자만 칠하고, 같은 내용을 다시 불러와도 10초 동안 지우지 않는다(2026-12-12 사용자 점검). */
import { afterEach, beforeAll, expect, test, vi } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const OLD = '징계혐의자는 2026. 11. 3. 21:30경 2생활관에서 피해자 A(후임 일병)에게 소리를 질러 폭언하였다.';
const NEW = OLD.replace('2생활관', '가상 행정반');
let text = OLD;
vi.mock('../../lib/api', () => ({
  newKey: () => 'k',
  invoke: async () => ({
    data: {
      type_id: 'D09A', title: '징계혐의사실', available: true, reason: null, form_label: '붙임', missing: [],
      layout: {
        page: { width: 59528, height: 84188, margin: { left: 5669, right: 5669, top: 4251, bottom: 4251, header: 0, footer: 0 } },
        blocks: [{ type: 'p', align: 'LEFT', margin: { left: 0, right: 0, indent: 0, prev: 0, next: 0 }, line_spacing: { type: 'PERCENT', value: 160 },
          runs: [{ text, font: '맑은 고딕', size: 1000, bold: false, italic: false, underline: false, color: '#000', spacing: 0, ratio: 100 }], lines: null }],
      },
    },
    meta: {},
  }),
}));

import { FormPreview } from './FormPreview';

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
});
afterEach(() => { document.body.innerHTML = ''; vi.useRealTimers(); });

const flush = async () => { for (let i = 0; i < 5; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };

test('값이 바뀌면 바뀐 낱말만 칠하고, 판 번호만 오른 다시 불러오기에도 유지된다', async () => {
  const host = document.createElement('div');
  document.body.appendChild(host);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const root = createRoot(host);
  const doc = { type_id: 'D09A', title: '징계혐의사실', available: true } as never;
  const render = (rev: number) => act(() => {
    root.render(<QueryClientProvider client={qc}><FormPreview c={{ id: 'c1', revision: rev, current_step: 1 } as never} docs={[doc]} /></QueryClientProvider>);
  });
  render(1); await flush();
  expect(host.querySelector('.hwpx-flash')).toBeNull();
  const inMeasure = () => host.querySelectorAll('.hwpx-measure .hwpx-flash').length;
  text = NEW; render(2); await flush();
  expect([...host.querySelectorAll('.hwpx-flash')].filter((e) => !e.closest('.hwpx-measure')).map((e) => e.textContent).join('')).toBe('가상 행정반');
  expect(inMeasure()).toBe(0);  // 보이지 않는 측정용 사본에는 칠하지 않는다(e2e가 첫 강조를 보이는 것으로 기다림)
  render(3); await flush();  // 같은 내용(판 번호만 오름)
  expect([...host.querySelectorAll('.hwpx-flash')].filter((e) => !e.closest('.hwpx-measure')).map((e) => e.textContent).join('')).toBe('가상 행정반');
});
