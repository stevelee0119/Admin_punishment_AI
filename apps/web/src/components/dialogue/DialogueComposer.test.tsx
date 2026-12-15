/** '보완하기'로 고른 항목을 대화 입력창 위에 보여 주고, 보내면 지운다(2026-12-15 외부 감사: 예전에는 버튼이 아무 일도 하지 않음). */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { expect, test } from 'vitest';
import { useUi } from '../../lib/store';
import { focusPath } from '../case/SidePanel';
import { DialogueComposer } from './DialogueComposer';

test('보완하기는 항목 이름을 입력창 위에 보이고, 말을 보내면 사라진다', async () => {
  const sent: string[] = [];
  render(<DialogueComposer placeholder="답변 입력" sending={false} error={null} onSend={async (t) => { sent.push(t); }} />);
  await act(async () => { focusPath('/case/notice_doc_status', '고지서 교부 상태'); await new Promise((r) => setTimeout(r, 0)); });
  expect(screen.getByRole('status').textContent).toContain('고지서 교부 상태');
  expect(document.activeElement?.id).toBe('dialogue-input');
  const box = screen.getByLabelText('답변 입력');
  fireEvent.change(box, { target: { value: '12. 3. 교부했어요' } });
  await act(async () => { fireEvent.submit(box.closest('form')!); });
  expect(sent).toEqual(['12. 3. 교부했어요']);
  expect(useUi.getState().fillHint).toBeNull();
  expect(screen.queryByRole('status')).toBeNull();
});
