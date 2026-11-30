import { useQuery, useQueryClient } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import type { Case } from '../../lib/types';
import { Check, Warn } from '../icons';
import { ErrorBanner, Skeleton } from '../ui';
import { useIdemMutation } from './hooks';

type Live = { type_id: string; title: string; available: boolean; reason?: string; items: { label: string; value: unknown }[]; missing: { path: string; label: string }[] };

/** 단계의 대표 문서를 대화 안에서 자동으로 정리해 보여 준다(저장 전 미리보기). 입력이 바뀌면 다시 계산한다. */
export const LIVE_DOCS: Record<number, { type: string; after: string }> = {
  4: { type: 'D09', after: 's04_opinion' },
};

export function LiveDraftCard({ c, typeId }: { c: Case; typeId: string }) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ['live', c.id, typeId, c.revision],
    queryFn: async () => (await invoke<Live>('documents.livePreview', { params: { caseId: c.id, typeId } })).data,
  });
  const save = useIdemMutation<void, any>('documents.create', () => ({ params: { caseId: c.id }, body: { type_id: typeId, expected_revision: c.revision } }),
    () => qc.invalidateQueries({ queryKey: ['step', c.id] }));
  if (q.isLoading) return <Skeleton lines={3} />;
  if (q.isError) return <ErrorBanner error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data!;
  if (!d.available) return <p className="nt">{d.title}: {d.reason}</p>;
  const show = (x: unknown) => (Array.isArray(x) ? x.join('\n') : x == null ? '' : String(x));
  return (
    <div className="live-draft" aria-label={`${d.title} 초안`}>
      <p style={{ margin: 0 }}>입력하신 내용으로 <b>{d.title}</b> 초안을 정리했어요. 내용을 고치면 이 초안도 바로 바뀝니다.</p>
      <table className="tbl" style={{ marginTop: 6 }}><tbody>
        {d.items.map((it) => (
          <tr key={it.label}><td style={{ width: 110, verticalAlign: 'top' }}>{it.label}</td><td style={{ whiteSpace: 'pre-wrap' }}>{show(it.value)}</td></tr>
        ))}
      </tbody></table>
      {d.missing.length > 0
        ? <p className="nt w-t" style={{ display: 'flex', gap: 4, marginTop: 4 }}><Warn />아직 필요한 내용: {d.missing.map((m) => m.label).join(', ')}</p>
        : <p className="nt ok-t" style={{ display: 'flex', gap: 4, marginTop: 4 }}><Check />필요한 내용이 모두 들어갔어요.</p>}
      {save.error ? <ErrorBanner error={save.error} /> : null}
      <div className="row" style={{ gap: 8, minHeight: 0, marginTop: 4 }}>
        <button className="btn pri sm" disabled={save.isPending} onClick={() => save.mutate()}>공식 서식(HWPX) 초안으로 저장</button>
        {save.isSuccess && <span className="nt ok-t">저장했어요. 오른쪽 ‘문서 초안’에서 한글로 열 수 있어요.</span>}
      </div>
    </div>
  );
}
