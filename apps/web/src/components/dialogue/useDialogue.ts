import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';
import type { Case } from '../../lib/types';
import { useIdemMutation, useMessages, useRefreshCase } from '../case/hooks';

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
      .then(() => qc.invalidateQueries({ queryKey: ['messages', c.id, step] }))
      .catch((e) => { started.current = null; setStartError(e); });
  }, [active, c.id, step, msgs.isSuccess, msgs.data?.length, qc]);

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
    undo, undoing: undoM.isPending, undoError,
  };
}
