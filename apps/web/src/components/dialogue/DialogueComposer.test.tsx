/** '보완하기'로 고른 항목을 대화 입력창 위에 보여 주고, 보내면 지운다(2026-12-15 외부 감사: 예전에는 버튼이 아무 일도 하지 않음). */
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test } from 'vitest';
import { useUi } from '../../lib/store';
import { focusPath } from '../case/SidePanel';
import { DialogueComposer } from './DialogueComposer';

afterEach(cleanup);  // 입력창 id가 같아 앞 시험의 화면이 남으면 그쪽이 잡힌다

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

test('주민등록번호 꼴이 있으면 보내기 전에 한 번 알리고, 같은 글로 다시 보내면 보낸다(2026-12-25, 가이드라인 UJ 2-2-c)', async () => {
  const sent: string[] = [];
  render(<DialogueComposer placeholder="답변 입력" sending={false} error={null} onSend={async (t) => { sent.push(t); }} />);
  const box = screen.getByLabelText('답변 입력');
  fireEvent.change(box, { target: { value: '피해자 주민번호는 990101-1234567이에요' } });
  await act(async () => { fireEvent.submit(box.closest('form')!); });
  expect(sent).toEqual([]);
  expect(screen.getByRole('alert').textContent).toContain('주민등록번호로 보이는 숫자');
  await act(async () => { fireEvent.submit(box.closest('form')!); });
  expect(sent).toEqual(['피해자 주민번호는 990101-1234567이에요']);
});

test('군번·날짜·전화번호는 주민등록번호로 보지 않는다', async () => {
  const sent: string[] = [];
  render(<DialogueComposer placeholder="답변 입력" sending={false} error={null} onSend={async (t) => { sent.push(t); }} />);
  const box = screen.getByLabelText('답변 입력');
  for (const t of ['군번은 06-10129예요', '2026. 12. 3. 14:00에 열렸어요', '제출처는 인사과 02-748-1234예요', '25-76012345']) {
    fireEvent.change(box, { target: { value: t } });
    await act(async () => { fireEvent.submit(box.closest('form')!); });
  }
  expect(sent.length).toBe(4);
  expect(screen.queryByRole('alert')).toBeNull();
});
