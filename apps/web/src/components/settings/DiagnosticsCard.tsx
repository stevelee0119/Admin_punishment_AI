import { useMutation } from '@tanstack/react-query';
import { ApiError, invoke } from '../../lib/api';
import { ErrorBanner } from '../ui';

/** 진단 정보(2026-12-17 점검): 문제가 생겼을 때 담당자에게 건넬 글. 먼저 보여 주고, 본 그대로 저장한다. */
export function DiagnosticsCard() {
  const view = useMutation({ mutationFn: async () => (await invoke<{ diagnostic_id: string; text: string }>('system.diagnostics')).data,
    onSuccess: () => save.reset() });
  const save = useMutation({ mutationFn: async (id: string) =>
    (await invoke<{ file_name: string }>('system.diagnosticsSave', { body: { diagnostic_id: id } })).data });
  const cancelled = save.error instanceof ApiError && save.error.code === 'CANCELLED';
  return (
    <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <b>진단 정보</b>
      <p className="nt">프로그램이 멈추거나 느릴 때 담당자에게 전할 수 있게 PC 사양, AI 모델 상태, 최근 오류 기록을 글 하나로 모아요.
        사건 내용·이름·비밀번호는 넣지 않아요. 저장하기 전에 아래에서 내용을 확인해 주세요.</p>
      <div style={{ display: 'flex', gap: 8 }}>
        <button type="button" className="btn" disabled={view.isPending} onClick={() => view.mutate()}>{view.data ? '다시 만들기' : '진단 정보 보기'}</button>
        {view.data && <button type="button" className="btn pri" disabled={save.isPending} onClick={() => save.mutate(view.data.diagnostic_id)}>파일로 저장</button>}
      </div>
      {view.data && <textarea className="inp" readOnly aria-label="진단 정보 내용" value={view.data.text}
        style={{ height: 260, fontFamily: 'monospace', fontSize: 12, whiteSpace: 'pre', resize: 'vertical' }} />}
      {view.error ? <ErrorBanner error={view.error} /> : null}
      {save.error && !cancelled ? <ErrorBanner error={save.error} /> : null}
      {save.data && <p className="nt ok-t" role="status">저장했어요: {save.data.file_name}</p>}
    </div>
  );
}
