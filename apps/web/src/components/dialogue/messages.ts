import type { Message } from '../../lib/types';

/** 대화 엔진(계획 2) 메시지 종류 → 말풍선 종류. 5~10단계의 후보 확인 메시지 등은 'other'. */
export type Kind = 'user' | 'intro' | 'question' | 'applied' | 'advice' | 'answer' | 'notice' | 'done' | 'highlight' | 'facts' | 'other';

const KINDS: Record<string, Kind> = {
  user_text: 'user', intro: 'intro', question: 'question', applied: 'applied', advice: 'advice',
  answer: 'answer', notice: 'notice', step_done: 'done', answer_highlight: 'highlight', facts: 'facts',
};

export function kindOf(m: Message): Kind {
  return KINDS[m.type] ?? 'other';
}

export function lastQuestion(msgs: Message[]): any | null {
  for (let i = msgs.length - 1; i >= 0; i--) if (msgs[i].type === 'question') return msgs[i].payload;
  return null;
}

/** 이 단계의 질문이 모두 끝났는가: 마지막 질문 뒤에 단계 정리(step_done)가 왔다. */
export function questionsFinished(msgs: Message[]): boolean {
  for (let i = msgs.length - 1; i >= 0; i--) {
    if (msgs[i].type === 'step_done') return true;
    if (msgs[i].type === 'question') return false;
  }
  return false;
}

export const DEFAULT_PLACEHOLDER = '답변이나 궁금한 점을 입력하세요. Enter 전송, Shift+Enter 줄바꿈';
/** 정보 입력이 끝난 뒤의 입력창 안내(마지막 질문의 예시를 계속 보이지 않는다, 2026-12-11 사용자 점검). */
export const FINISHED_PLACEHOLDER = '질문이나 도움이 필요하시면 말씀해 주세요';

/** 입력창 안내 문구는 지금 질문의 예시로 바뀐다(대본 §1). 질문이 끝났으면 FINISHED_PLACEHOLDER. */
export function placeholderFor(q: any | null, finished = false): string {
  if (finished) return FINISHED_PLACEHOLDER;
  return q?.example ? `답변 입력 (예: ${q.example})` : DEFAULT_PLACEHOLDER;
}

/** 답 하나가 반영한 내용만 되돌릴 수 있다(혐의사실 확정 알림 등은 대상 아님). */
export function canUndo(m: Message): boolean {
  return m.type === 'applied' && !!m.payload?.undo_message_id;
}

/** 근거 인용 답변에 딸린 '답하는 문장 강조' 메시지(계획 5, 원문 강조형). */
export function highlightFor(msgs: Message[], answerId: string): Message | undefined {
  return msgs.find((m) => m.type === 'answer_highlight' && m.payload?.for === answerId);
}

/** 강조를 아직 요청하지 않은 근거 인용 답변인지(AI를 쓸 수 있을 때만). */
export function needsHighlight(m: Message, msgs: Message[]): boolean {
  return m.type === 'answer' && m.payload?.status === 'cited' && m.payload?.highlight === 'pending' && !highlightFor(msgs, m.id);
}

/** 서버(dialogue/qa.sentences)와 같은 규칙으로 근거 문장에 번호를 붙인다: '다.' 뒤에서 나누되 바로 뒤가 목록 번호면 붙여 둔다. */
export function sentenceList(sources: { quotes: string[] }[]): { label: string; source: number; text: string }[] {
  const out: { label: string; source: number; text: string }[] = [];
  sources.forEach((s, i) => {
    let j = 0;
    for (const q of s.quotes ?? []) {
      for (const t of q.split(/(?<=다\.)\s+(?!\d+\.\s)/)) {
        const x = t.trim();
        if (x) { j += 1; out.push({ label: `${i + 1}-${j}`, source: i + 1, text: x }); }
      }
    }
  });
  return out;
}

/** 추천 목록이 붙은 질문은 목록 앞 문장만 보인다. 첫 추천 건명 앞 ' 1. '에서 자른다
 * (날짜 '12. 1.' 속 ' 1. '에서 잘리던 오류, 2026-12-06). */
export function questionLead(p: { text?: string; recommendations?: { category: string }[] }): string {
  const text = p.text ?? '';
  const first = p.recommendations?.[0]?.category;
  if (!first) return text;
  const k = text.lastIndexOf(' 1. ' + first);
  return k >= 0 ? text.slice(0, k) : text;
}
