import { expect, test } from 'vitest';
import type { Message } from '../../lib/types';
import { canUndo, kindOf, lastQuestion, placeholderFor } from './messages';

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
