import { expect, test } from 'vitest';
import type { Message } from '../../lib/types';
import { canUndo, highlightFor, kindOf, lastQuestion, needsHighlight, placeholderFor, questionLead, questionsFinished, sentenceList } from './messages';

const m = (type: string, payload: any = {}): Message => ({ id: type + Math.random(), step: 1, role: 'assistant', type, payload, created_at: '' });

test('kindOf maps engine kinds', () => {
  expect(kindOf(m('user_text'))).toBe('user');
  expect(kindOf(m('step_done'))).toBe('done');
  expect(kindOf(m('applied'))).toBe('applied');
  expect(kindOf(m('candidate_review'))).toBe('other');
});

test('placeholder uses current question example', () => {
  const msgs = [m('question', { text: '언제였나요?', example: '2026년 11월 3일 21시 30분경' }), m('user_text', { text: 'x' })];
  expect(placeholderFor(lastQuestion(msgs))).toBe('답변 입력 (예: 2026년 11월 3일 21시 30분경)');
  expect(placeholderFor(null)).toContain('Enter 전송');
});

test('canUndo only for applied with undo id', () => {
  expect(canUndo(m('applied', { undo_message_id: 'u1' }))).toBe(true);
  expect(canUndo(m('applied', { text: '혐의사실 v1을 확정했어요.', changes: [] }))).toBe(false);
});

test('kindOf maps highlight and facts', () => {
  expect(kindOf(m('answer_highlight'))).toBe('highlight');
  expect(kindOf(m('facts'))).toBe('facts');
});

test('highlight lookup and need', () => {
  const ans = { ...m('answer', { status: 'cited', highlight: 'pending', sources: [] }), id: 'a1' };
  const other = { ...m('answer', { status: 'withheld' }), id: 'a2' };
  expect(needsHighlight(ans, [ans])).toBe(true);
  expect(needsHighlight(other, [other])).toBe(false);
  expect(needsHighlight({ ...ans, payload: { ...ans.payload, highlight: 'unavailable' } }, [ans])).toBe(false);
  const hl = { ...m('answer_highlight', { for: 'a1', state: 'ok', picks: [] }), id: 'h1' };
  expect(highlightFor([ans, hl], 'a1')?.id).toBe('h1');
  expect(needsHighlight(ans, [ans, hl])).toBe(false);
});

test('sentenceList matches server numbering and keeps lists together', () => {
  const st = sentenceList([{ quotes: ['①가를 해야 한다. 다만, 나는 할 수 있다.'] }, { quotes: ['① 다음 각 호의 기간이 지나면 하지 못한다. 1. 경우 : 10년 2. 경우: 5년'] }]);
  expect(st.map((x) => x.label)).toEqual(['1-1', '1-2', '2-1']);
  expect(st[2].text).toContain('10년');
});

test('questionLead: 날짜 속 " 1. "에서 자르지 않고 첫 추천 건명 앞에서 자른다(2026-12-06)', () => {
  const lead = '첫 번째 일(12. 1. 15:00경 행정반)에 대해 여쭤볼게요. 징계건명을 골라 주세요.';
  const text = `${lead} 1. 품위유지의무위반(그 밖의 비행사실) — 이유 / 2. 성실의무위반 — 이유`;
  expect(questionLead({ text, recommendations: [{ category: '품위유지의무위반(그 밖의 비행사실)' }] })).toBe(lead);
  expect(questionLead({ text: '그대로' })).toBe('그대로');
});

test('질문이 모두 끝난 뒤에는 마지막 질문의 예시 대신 도움 안내를 보인다(2026-12-11)', () => {
  const q = { id: 'q', type: 'question', payload: { slot: 'notice', example: '없어요' } } as any;
  const done = { id: 'd', type: 'step_done', payload: { text: '1단계 정리가 끝났어요' } } as any;
  expect(questionsFinished([q])).toBe(false);
  expect(questionsFinished([q, done])).toBe(true);
  expect(questionsFinished([done, q])).toBe(false);
  expect(placeholderFor(q.payload, questionsFinished([q, done]))).toBe('질문이나 도움이 필요하시면 말씀해 주세요');
  expect(placeholderFor(q.payload, false)).toBe('답변 입력 (예: 없어요)');
});
