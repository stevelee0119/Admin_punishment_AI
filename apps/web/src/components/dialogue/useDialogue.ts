import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, invoke, newKey } from '../../lib/api';
import type { Case } from '../../lib/types';
import { useIdemMutation, useMessages, useRefreshCase } from '../case/hooks';
import { needsHighlight } from './messages';

/**
 * 1~4단계 대화: 단계 시작(한 번), 보내기, 되돌리기.
 * - 종결·보관 사건이거나 이미 대화가 있으면 시작을 부르지 않는다. 다만 프로그램이 업데이트된 뒤 처음 여는 단계(resume)는 새 절차로 이어 달라고 한 번 부른다. StrictMode에서 effect가 두 번 돌아도 한 번만 부른다.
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
  const resume = c.steps.find((s) => s.step === step)?.resume === true;
  useEffect(() => {
    const key = `${c.id}:${step}`;
    if (!active || !msgs.isSuccess || (msgs.data.length > 0 && !resume) || started.current === key) return;
    started.current = key;
    invoke('dialogue.start', { params: { caseId: c.id }, body: { step }, idempotencyKey: newKey() })
      // 시작 때 자동으로 값을 넣을 수 있어(5단계 징계부가금 자동 판단, 2026-12-05) 사건도 다시 읽는다 — 첫 답이 옛 버전으로 거절되지 않게
      .then(() => Promise.all([qc.invalidateQueries({ queryKey: ['messages', c.id, step] }), refresh()]))
      .catch((e) => { started.current = null; setStartError(e); });
  }, [active, c.id, step, msgs.isSuccess, msgs.data?.length, resume, qc]);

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
  // 가장 최근 정리 요청의 결과(고칠 곳 없음이면 팝업이 캐릭터 화면을 3초 보인다, 2026-12-14)
  const lastPolish = [...list].reverse().find((m) => m.payload?.polish === 'pending');
  const polishResult = lastPolish ? list.find((x) => x.payload?.polish_for === lastPolish.id && x.payload?.polish_result)?.payload?.polish_result : undefined;
  useEffect(() => {
    const all = msgs.data ?? [];
    for (const m of all) {
      if (m.payload?.polish !== 'pending' || all.some((x) => x.payload?.polish_for === m.id) || polishAsked.current.has(m.id) || hlFailed.has(`polish:${m.id}`)) continue;
      polishAsked.current.add(m.id);
      invoke('messages.polish', { params: { caseId: c.id, messageId: m.id }, body: {}, idempotencyKey: newKey() })
        .then(() => Promise.all([qc.invalidateQueries({ queryKey: ['messages', c.id, step] }), refresh(), qc.invalidateQueries({ queryKey: ['layout', c.id] })]))
        .catch(() => { polishAsked.current.delete(m.id); setHlFailed((x) => new Set(x).add(`polish:${m.id}`)); });
    }
  }, [msgs.data, c.id, step, qc, hlFailed]);

  // 2단계 마지막: 같은 징계건명 사실 묶기 — 1단계 문장 정리와 같은 흐름(알림 → 요청 → 결과·단계 정리, 2026-12-14 사용자 요청)
  const groupNote = list.find((m) => m.payload?.group === 'pending' && !list.some((x) => x.payload?.group_for === m.id) && !hlFailed.has(`group:${m.id}`));
  const grouping = groupNote !== undefined;
  const groupCount: number = Number(groupNote?.payload?.count) || 2;
  const lastGroup = [...list].reverse().find((m) => m.payload?.group === 'pending');
  const groupResultRaw = lastGroup ? list.find((x) => x.payload?.group_for === lastGroup.id && x.payload?.group_result)?.payload?.group_result : undefined;
  const groupResult = groupResultRaw === 'none' ? 'kept' : groupResultRaw ? 'changed' : undefined;
  // 2단계 추천: '추천하고 있어요' 알림이 오면 추천 질문 요청을 한 번만 보낸다(기다림 화면은 DialogueView가 그 알림 자리에 그림)
  const runOnce = useRef<Set<string>>(new Set());
  useEffect(() => {
    const all = msgs.data ?? [];
    const jobs: [string, 'group' | 'recommend', string][] = [
      ['group', 'group', 'messages.group'], ['recommend', 'recommend', 'messages.recommend'],
    ].flatMap(([field, kind, op]) => all
      .filter((m) => m.payload?.[field] === 'pending' && !all.some((x) => x.payload?.[`${field}_for`] === m.id))
      .map((m) => [m.id, kind as 'group' | 'recommend', op] as [string, 'group' | 'recommend', string]));
    for (const [id, kind, op] of jobs) {
      const k = `${kind}:${id}`;
      if (runOnce.current.has(k) || hlFailed.has(k)) continue;
      runOnce.current.add(k);
      invoke(op, { params: { caseId: c.id, messageId: id }, body: {}, idempotencyKey: newKey() })
        .then(() => Promise.all([qc.invalidateQueries({ queryKey: ['messages', c.id, step] }), refresh(), qc.invalidateQueries({ queryKey: ['layout', c.id] })]))
        .catch(() => { runOnce.current.delete(k); setHlFailed((x) => new Set(x).add(k)); });
    }
  }, [msgs.data, c.id, step, qc, hlFailed]);
  // 실패한 AI 작업(문장 정리·사실 묶기·추천)은 다음 화면 갱신 때 몰래 다시 돌리지 않고, '다시 시도'를 누를 때만 다시 보낸다(2026-12-15 외부 감사)
  const retryJob = (key: string) => setHlFailed((x) => { const n = new Set(x); n.delete(key); return n; });
  const recommending = list.some((m) => m.payload?.recommend === 'pending' && !list.some((x) => x.payload?.recommend_for === m.id) && !hlFailed.has(`recommend:${m.id}`));

  const send = useIdemMutation<string, unknown>('dialogue.message',
    (text) => ({ params: { caseId: c.id }, body: { step, text, expected_revision: c.revision } }), refresh);
  // 멈추기(2026-12-26 사용자 요청): AI가 말을 읽는 동안만 멈춘다. 멈추면 서버가 아무것도 저장하지 않고, 쓴 글은 입력창에 남는다.
  // 값이 이미 반영되기 시작했으면 서버가 멈추지 않고(stopping: false) 끝까지 처리한다 — 그때는 '취소해 주세요'로 되돌린다.
  const [stopState, setStopState] = useState<'idle' | 'stopping' | 'late'>('idle');
  const wasStopped = send.error instanceof ApiError && send.error.code === 'TURN_STOPPED';
  async function stop() {
    setStopState('stopping');
    try {
      const r = await invoke<{ stopping: boolean }>('dialogue.cancel', { params: { caseId: c.id }, body: {}, idempotencyKey: newKey() });
      if (!r.data.stopping) setStopState('late');
    } catch { setStopState('idle'); }
  }
  async function sendText(text: string) {
    setStopState('idle');
    try { return await send.mutateAsync(text); } catch (e) {
      // 처리하는 동안 화면이 목록을 다시 읽었으면 지워진 말이 남아 있을 수 있다
      if (e instanceof ApiError && e.code === 'TURN_STOPPED') await qc.invalidateQueries({ queryKey: ['messages', c.id, step] });
      throw e;
    }
  }
  const [undoError, setUndoError] = useState<Record<string, unknown>>({});
  const undoM = useIdemMutation<string, unknown>('messages.undo',
    (mid) => ({ params: { caseId: c.id, messageId: mid }, body: { expected_revision: c.revision, step } }), refresh);
  async function undo(messageId: string) {
    setUndoError((e) => ({ ...e, [messageId]: null }));
    try { await undoM.mutateAsync(messageId); } catch (e) { setUndoError((x) => ({ ...x, [messageId]: e })); }
  }
  return {
    messages: msgs.data ?? [], loading: msgs.isLoading, listError: msgs.error || startError,
    send: sendText, sending: send.isPending, sendError: wasStopped ? null : send.error, stopped: wasStopped && !send.isPending, stop, stopState,
    pendingText: send.isPending ? (send.variables as string | undefined) ?? null : null,  // 보내는 동안 내 말과 '답 정리 중'을 먼저 보여 줌
    undo, undoing: undoM.isPending, undoError, hlFailed, retryJob, polishing, polishCount, polishResult,
    grouping, groupCount, groupResult: groupResult as 'changed' | 'kept' | undefined, recommending,
  };
}
