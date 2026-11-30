import type { Message } from '../../lib/types';

/** 대화 엔진(계획 2) 메시지 종류 → 말풍선 종류. 5~10단계의 후보 확인 메시지 등은 'other'. */
export type Kind = 'user' | 'intro' | 'question' | 'applied' | 'advice' | 'answer' | 'notice' | 'done' | 'other';

const KINDS: Record<string, Kind> = {
  user_text: 'user', intro: 'intro', question: 'question', applied: 'applied', advice: 'advice',
  answer: 'answer', notice: 'notice', step_done: 'done',
};

export function kindOf(m: Message): Kind {
  return KINDS[m.type] ?? 'other';
}

export function lastQuestion(msgs: Message[]): any | null {
  for (let i = msgs.length - 1; i >= 0; i--) if (msgs[i].type === 'question') return msgs[i].payload;
  return null;
}

export const DEFAULT_PLACEHOLDER = '답변이나 궁금한 점을 입력하세요. Enter 전송, Shift+Enter 줄바꿈';

/** 입력창 안내 문구는 지금 질문의 예시로 바뀐다(대본 §1). */
export function placeholderFor(q: any | null): string {
  return q?.example ? `답변 입력 (예: ${q.example})` : DEFAULT_PLACEHOLDER;
}

/** 답 하나가 반영한 내용만 되돌릴 수 있다(혐의사실 확정 알림 등은 대상 아님). */
export function canUndo(m: Message): boolean {
  return m.type === 'applied' && !!m.payload?.undo_message_id;
}
