import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { expect, test, vi } from 'vitest';
import type { Case } from '../../lib/types';
import { useDialogue } from './useDialogue';

const calls: string[] = [];
vi.mock('../../lib/api', async (orig) => ({
  ...(await orig<object>()),
  invoke: vi.fn(async (op: string) => {
    calls.push(op);
    return { data: op === 'messages.list' ? [{ id: 'm1', type: 'question', role: 'assistant', payload: { text: '?' } }] : [] };
  }),
}));

function open(resume: boolean) {
  calls.length = 0;
  const c = { id: 'c1', lifecycle: 'active', revision: 1, current_step: 2, steps: [{ step: 2, state: 'active', needs_review: false, resume }] } as unknown as Case;
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return renderHook(() => useDialogue(c, 2), { wrapper: ({ children }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider> });
}

test('업데이트 뒤 처음 여는 단계는 대화가 있어도 한 번 이어 준다', async () => {
  open(true);
  await waitFor(() => expect(calls.filter((x) => x === 'dialogue.start')).toHaveLength(1));
});

test('이미 대화가 있는 단계는 시작을 다시 부르지 않는다', async () => {
  const { result } = open(false);
  await waitFor(() => expect(result.current).toBeTruthy());
  await new Promise((r) => setTimeout(r, 50));
  expect(calls).not.toContain('dialogue.start');
});
