import type { Case } from '../../lib/types';
import { Warn } from '../icons';
import { ErrorBanner } from '../ui';
import { useIdemMutation, useRefreshCase } from './hooks';
import { LifecycleControl } from './LaterForms';

/** 종결(보관) 상태와 정정 영향(재검토 필요)을 단계 화면 위에 알린다(§6.5, §12.6). */
export function CaseBanners({ c, viewing }: { c: Case; viewing: number }) {
  const refresh = useRefreshCase(c.id);
  const reopen = useIdemMutation<void, any>('cases.lifecycle', () => ({ params: { caseId: c.id }, body: { action: 'reopen', expected_revision: c.revision } }), refresh);
  const ack = useIdemMutation<void, any>('steps.acknowledge', () => ({ params: { caseId: c.id, step: viewing }, body: { expected_revision: c.revision } }), refresh);
  const st = c.steps.find((s) => s.step === viewing);
  return (
    <>
      {c.lifecycle === 'closed' && (
        <div className="banner info" role="status">
          <span style={{ flex: 1 }}>
            종결(보관)된 사건입니다{c.closed_at ? ` · ${new Date(c.closed_at).toLocaleDateString('ko-KR')}` : ''}{c.close_reason ? ` · ${c.close_reason}` : ''}.
            자료는 삭제되지 않았으며, 수정하려면 재개해 주세요.
          </span>
          <button className="btn sm" disabled={reopen.isPending} onClick={() => reopen.mutate()}>재개</button>
        </div>
      )}
      {reopen.error ? <ErrorBanner error={reopen.error} /> : null}
      {['suspended', 'waiting', 'transferred'].includes(c.lifecycle) && (
        <div className="banner w" role="status" style={{ flexDirection: 'column', alignItems: 'stretch' }}>
          <span><b>{{ suspended: '절차 중지', waiting: '회신 대기', transferred: '이송' }[c.lifecycle]}</b>
            {c.lifecycle_since ? ` · ${c.lifecycle_since}` : ''}{c.lifecycle_reason ? ` · ${c.lifecycle_reason}` : ''}</span>
          <span className="nt">정보 입력과 문서 초안은 계속 할 수 있어요. 다음 단계 진행은 재개한 뒤에 할 수 있어요.</span>
          <LifecycleControl c={c} />
        </div>
      )}
      {st?.needs_review && (
        <div className="banner w" role="status">
          <Warn />
          <span style={{ flex: 1 }}>이 단계를 진행한 뒤 관련 정보가 바뀌었습니다. 영향받는 문서는 ‘재검토 필요’로 표시되며, 기존 파일과 진행 기록은 그대로 있습니다.</span>
          <button className="btn sm" disabled={ack.isPending || c.lifecycle !== 'active'} onClick={() => ack.mutate()}>재검토 확인</button>
        </div>
      )}
      {ack.error ? <ErrorBanner error={ack.error} /> : null}
    </>
  );
}
