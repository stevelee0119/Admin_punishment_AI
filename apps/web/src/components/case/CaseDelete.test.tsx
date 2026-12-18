import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test } from 'vitest';
import { DeleteCaseButton } from './CaseDelete';

const row = { id: 'c1', title: '가상 사건', internal_number: 'DA-1', revision: 1, lifecycle: 'active', current_step: 1 } as any;
function open(pending: number) {
  (window as any).da = { invoke: async (op: string) => ({ status: 200, body: { data: op === 'cases.deletionPreviewMany'
    ? { preview_token: 't', confirm_text: 'x', counts: { messages: 1, documents: 1, document_versions: 1 }, notices: [] }
    : { deleted: 1, open_copies: { removed: 0, pending } } } }) };
  render(<QueryClientProvider client={new QueryClient()}><DeleteCaseButton c={row} /></QueryClientProvider>);
  fireEvent.click(screen.getByText('삭제'));
}
const confirm = async () => { await screen.findByText(/지울 내용/); fireEvent.click(screen.getAllByText('삭제').at(-1)!); };
afterEach(() => { cleanup(); delete (window as any).da; });

test('삭제 확인 창이 한글 사본도 지운다고 알리고, 지운 뒤 닫힌다', async () => {
  open(0);
  expect(screen.getByRole('alertdialog').textContent).toContain('한글에서 수정’으로 연 사본도 함께 지워요');
  await confirm();
  await expect.poll(() => screen.queryByRole('alertdialog')).toBeNull();
});

test('한글에서 열려 있어 남은 사본이 있으면 알린다', async () => {
  open(2);
  await confirm();
  expect((await screen.findByText(/사본 2개는 아직 지우지 못했어요/)).textContent).toContain('한글을 닫은 뒤');
  fireEvent.click(screen.getByText('닫기'));
  expect(screen.queryByRole('alertdialog')).toBeNull();
});
