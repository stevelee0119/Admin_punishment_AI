import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';
import type { Case } from '../../lib/types';
import { useIdemMutation, useMessages, useRefreshCase } from '../case/hooks';
import { needsHighlight } from './messages';

/**
 * 1~4단계 대화: 단계 시작(한 번), 보내기, 되돌리기.
 * - 종결·보관 사건이거나 이미 대화가 있으면 시작을 부르지 않는다. StrictMode에서 effect가 두 번 돌아도 한 번만 부른다.
 * - 입력한 문장은 화면 상태에만 둔다(저장소에 남기지 않음).
 */
export function useDialogue(c: Case, step: number) {
  const qc = useQueryClient();
  const msgs = useMessages(c.id, step);
  const refreshCase = useRefreshCase(c.id);
  const refresh = () => Promise.all([refreshCase(), qc.invalidateQueries({ queryKey: ['step', c.id] })]).then(() => undefined);
  const started = useRef<string | null>(null);
  const [startError, setStartError] = useState<unknown>(null);
  const active = c.lifecycle === 'active';
  useEffect(() => {
    const key = `${c.id}:${step}`;
    if (!active || !msgs.isSuccess || msgs.data.length > 0 || started.current === key) return;
    started.current = key;
    invoke('dialogue.start', { params: { caseId: c.id }, body: { step }, idempotencyKey: newKey() })
      // 시작 때 자동으로 값을 넣을 수 있어(5단계 징계부가금 자동 판단, 2026-12-05) 사건도 다시 읽는다 — 첫 답이 옛 버전으로 거절되지 않게
      .then(() => Promise.all([qc.invalidateQueries({ queryKey: ['messages', c.id, step] }), refresh()]))
      .catch((e) => { started.current = null; setStartError(e); });
  }, [active, c.id, step, msgs.isSuccess, msgs.data?.length, qc]);

  // 근거 인용 답변이 오면 '답하는 문장 강조'를 한 번만 요청한다(AI가 원문 문장 번호만 고름, 수 초~수십 초).
  const asked = useRef<Set<string>>(new Set());
  const [hlFailed, setHlFailed] = useState<Set<string>>(new Set());
  useEffect(() => {
    const list = msgs.data ?? [];
    for (const m of list) {
      if (!needsHighlight(m, list) || asked.current.has(m.id)) continue;
      asked.current.add(m.id);
      invoke('messages.highlight', { params: { caseId: c.id, messageId: m.id }, body: {}, idempotencyKey: newKey() })
        .then(() => qc.invalidateQueries({ queryKey: ['messages', c.id, step] }))
        .catch(() => setHlFailed((x) => new Set(x).add(m.id)));
    }
  }, [msgs.data, c.id, step, qc]);

  // 강조가 나온 뒤 AI 설명을 따로 한 번만 요청한다(2026-12-02: 강조를 먼저 보이고 설명은 '설명 정리 중…' 뒤에 붙음).
  const explained = useRef<Set<string>>(new Set());
  useEffect(() => {
    for (const h of msgs.data ?? []) {
      const answerId = h.payload?.for;
      if (h.type !== 'answer_highlight' || h.payload?.explanation?.state !== 'pending' || !answerId || explained.current.has(answerId)) continue;
      explained.current.add(answerId);
      invoke('messages.explain', { params: { caseId: c.id, messageId: answerId }, body: {}, idempotencyKey: newKey() })
        .then(() => qc.invalidateQueries({ queryKey: ['messages', c.id, step] }))
        .catch(() => setHlFailed((x) => new Set(x).add(`ex:${answerId}`)));  // 설명 실패는 'ex:답변 id'로 같은 목록에 둔다
    }
  }, [msgs.data, c.id, step, qc]);

  // 1단계 마무리: '문장을 정리하고 있어요' 알림이 오면 정리 요청을 한 번만 보낸다(2026-12-11). 결과(노란 표시)와 단계 정리 메시지가 뒤따른다.
  const polishAsked = useRef<Set<string>>(new Set());
  const list = msgs.data ?? [];
  const polishNote = list.find((m) => m.payload?.polish === 'pending' && !list.some((x) => x.payload?.polish_for === m.id) && !hlFailed.has(`polish:${m.id}`));
  const polishing = polishNote !== undefined;
  const polishCount: number = Number(polishNote?.payload?.count) || 1;  // 정리할 문장 수(진행 막대의 예상 시간)
  useEffect(() => {
    const all = msgs.data ?? [];
    for (const m of all) {
      if (m.payload?.polish !== 'pending' || all.some((x) => x.payload?.polish_for === m.id) || polishAsked.current.has(m.id)) continue;
      polishAsked.current.add(m.id);
      invoke('messages.polish', { params: { caseId: c.id, messageId: m.id }, body: {}, idempotencyKey: newKey() })
        .then(() => Promise.all([qc.invalidateQueries({ queryKey: ['messages', c.id, step] }), refresh(), qc.invalidateQueries({ queryKey: ['layout', c.id] })]))
        .catch(() => { polishAsked.current.delete(m.id); setHlFailed((x) => new Set(x).add(`polish:${m.id}`)); });
    }
  }, [msgs.data, c.id, step, qc]);

  const send = useIdemMutation<string, unknown>('dialogue.message',
    (text) => ({ params: { caseId: c.id }, body: { step, text, expected_revision: c.revision } }), refresh);
  const [undoError, setUndoError] = useState<Record<string, unknown>>({});
  const undoM = useIdemMutation<string, unknown>('messages.undo',
    (mid) => ({ params: { caseId: c.id, messageId: mid }, body: { expected_revision: c.revision, step } }), refresh);
  async function undo(messageId: string) {
    setUndoError((e) => ({ ...e, [messageId]: null }));
    try { await undoM.mutateAsync(messageId); } catch (e) { setUndoError((x) => ({ ...x, [messageId]: e })); }
  }
  return {
    messages: msgs.data ?? [], loading: msgs.isLoading, listError: msgs.error || startError,
    send: (text: string) => send.mutateAsync(text), sending: send.isPending, sendError: send.error,
    pendingText: send.isPending ? (send.variables as string | undefined) ?? null : null,  // 보내는 동안 내 말과 '답 정리 중'을 먼저 보여 줌
    undo, undoing: undoM.isPending, undoError, hlFailed, polishing, polishCount,
  };
}
