import { useRef } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, invoke, newKey } from '../../lib/api';
import type { Case, Evaluation, Message, StepInfo } from '../../lib/types';

export const caseKey = (id: string) => ['case', id];

export function useCase(caseId: string) {
  return useQuery({ queryKey: caseKey(caseId), queryFn: async () => (await invoke<Case>('cases.get', { params: { caseId } })).data });
}

export function useStep(caseId: string, step: number, revision: number | undefined) {
  return useQuery({
    queryKey: ['step', caseId, step, revision],
    enabled: revision !== undefined,
    // 값이 바뀔 때 우측 패널이 '불러오는 중'으로 바뀌어 서식이 사라졌다 나타나지 않게, 같은 단계의 이전 정보를 유지한다.
    placeholderData: (prev: StepInfo | undefined, q: any) => (q?.queryKey?.[2] === step ? prev : undefined),
    queryFn: async () => (await invoke<StepInfo>('steps.get', { params: { caseId, step } })).data,
  });
}

/** 일반 점검(우측 '점검' 탭). 사건 revision이 바뀔 때마다 서버에서 다시 평가한다. 프론트에서 규칙을 계산하지 않는다. */
export function useEvaluation(caseId: string, step: number, revision: number | undefined) {
  return useQuery({
    queryKey: ['eval', caseId, step, revision],
    enabled: revision !== undefined,
    queryFn: async () => (await invoke<Evaluation>('cases.evaluate', { params: { caseId }, body: { purpose: 'general', step } })).data,
  });
}

export function useMessages(caseId: string, step: number) {
  return useQuery({
    queryKey: ['messages', caseId, step],
    queryFn: async () => (await invoke<Message[]>('messages.list', { params: { caseId }, query: { step } })).data,
  });
}

/** 같은 사용자 동작의 재시도는 같은 Idempotency-Key를 쓰고, 성공하면 새 키를 발급한다. */
export function useIdemMutation<TVars, TRes>(
  op: string,
  build: (v: TVars) => { params?: any; body: any },
  onDone?: (r: TRes) => void | Promise<unknown>,
) {
  const qc = useQueryClient();
  const key = useRef(newKey());
  const lastBody = useRef<string>('');
  return useMutation({
    mutationFn: async (v: TVars) => {
      const req = build(v);
      const sig = JSON.stringify(req);
      if (sig !== lastBody.current) {
        key.current = newKey();
        lastBody.current = sig;
      }
      return (await invoke<TRes>(op, { ...req, idempotencyKey: key.current })).data;
    },
    // 다른 저장과 겹쳐 revision이 오래되었으면 사건을 다시 읽어 '다시 시도'가 최신 값으로 가도록 한다.
    onError: (e) => {
      if (e instanceof ApiError && (e.code === 'REVISION_CONFLICT' || e.code === 'CANDIDATE_STALE')) qc.invalidateQueries({ queryKey: ['case'] });
    },
    // 재조회가 끝날 때까지 mutation을 진행 중으로 둔다. 오래된 revision으로 다음 요청을 보내지 않기 위함.
    onSuccess: async (r) => {
      key.current = newKey();
      lastBody.current = '';
      await onDone?.(r);
    },
  });
}

export function useRefreshCase(caseId: string) {
  const qc = useQueryClient();
  // 활성 쿼리의 재조회가 끝날 때까지 기다릴 수 있게 Promise를 돌려준다(오래된 사건 상태로 화면을 그리지 않기 위함).
  return () => Promise.all([
    qc.invalidateQueries({ queryKey: caseKey(caseId) }),
    qc.invalidateQueries({ queryKey: ['messages', caseId] }),
    qc.invalidateQueries({ queryKey: ['cases'] }),
  ]).then(() => undefined);
}

export type Change = { path: string; value: unknown; knowledge_state?: 'known' | 'unknown' | 'explicitly_none' | 'not_applicable' };

/** 확정값 저장. 빈 문자열·빈 목록은 '미입력(unknown)'으로 보낸다. */
export function toChange(path: string, value: unknown): Change {
  const empty = value === null || value === undefined || (typeof value === 'string' && !value.trim());
  return empty ? { path, value: null, knowledge_state: 'unknown' } : { path, value: typeof value === 'string' ? value.trim() : value, knowledge_state: 'known' };
}

/** 현재 확정값과 같은 항목은 보내지 않는다. 입력 카드가 다른 경로로 확정된 값을 같은 값·빈 값으로 덮어쓰는 일을 줄인다. */
function currentCell(c: Case, path: string) {
  const [, scope, a, b] = path.split('/');
  if (scope === 'subject') return c.subject[a];
  if (scope === 'case') return c.case_fields[a];
  const coll = (c as any)[scope] as { id: string; fields: Record<string, any> }[] | undefined;
  return coll?.find((e) => e.id === a)?.fields[b];
}

export function onlyChanged(c: Case, changes: Change[]): Change[] {
  return changes.filter((ch) => {
    const cur = currentCell(c, ch.path);
    const ks = ch.knowledge_state ?? 'known';
    if (!cur) return !(ks === 'unknown' && (ch.value === null || ch.value === ''));
    return cur.knowledge_state !== ks || JSON.stringify(cur.value ?? null) !== JSON.stringify(ch.value ?? null);
  });
}

export function useSaveFacts(c: Case, onDone?: () => void) {
  const refresh = useRefreshCase(c.id);
  return useIdemMutation<Change[], Case>('cases.patchFacts', (changes) => ({ params: { caseId: c.id }, body: { expected_revision: c.revision, changes: onlyChanged(c, changes) } }),
    async () => { await refresh(); onDone?.(); });
}

export function useEntity(c: Case) {
  const refresh = useRefreshCase(c.id);
  const add = useIdemMutation<string, { entity_id: string }>('entities.add', (kind) => ({ params: { caseId: c.id }, body: { kind, expected_revision: c.revision } }), refresh);
  const archive = useIdemMutation<string, Case>('entities.archive', (id) => ({ params: { caseId: c.id, entityId: id }, body: { expected_revision: c.revision } }), refresh);
  return { add, archive };
}

export const fv = (e: { fields: Record<string, { value: any; knowledge_state: string }> }, k: string) => {
  const cell = e.fields[k];
  return cell && cell.knowledge_state === 'known' ? cell.value : null;
};
