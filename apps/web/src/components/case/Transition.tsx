import { useEffect, useRef, useState } from 'react';
import { BulbIcon } from '../illustrations';
import { useNavigate } from 'react-router-dom';
import { ApiError, invoke, newKey } from '../../lib/api';
import { STEP_TITLES, type Case, type Evaluation, type RuleResult } from '../../lib/types';
import { stepRoute } from '../../lib/route';
import { Check, Warn } from '../icons';
import { ErrorBanner } from '../ui';
import { useRefreshCase } from './hooks';
import { focusPath } from './SidePanel';

// 화면과 업무흐름 요약 '단계별로 사용자가 얻는 것'
const NEXT_HINT: Record<number, string> = {
  2: '행위마다 위반한 의무 조항과 징계건명을 정합니다.',
  3: '피해자 의사를 확인하고, 조사결과보고 증거요지에 넣을 자료를 정리합니다.',
  4: '조사 후 바뀐 사실을 반영하고 조사결과보고와 의결요구 여부를 검토합니다.',
  5: '고지·통지 문서와 실제 받은 일시, 위원 수·제척 여부를 정리하고 징계등 의결기록을 준비합니다.',
  6: '심의 기록과 표결 결과를 정리해 의결서를 작성합니다.',
  7: '징계권자의 조치(확인·감경·유예·심사청구)와 일자, 적법성심사·승인 여부를 기록합니다.',
  8: '처분서·수령증과 피해자 통보를 준비합니다.',
  9: '처분에 맞는 집행 관련 공문 초안과 보낼 곳을 안내합니다.',
  10: '결과보고와 기록 정리를 하고 사건을 종결합니다(종결하면 사건 자료 삭제).',
};

// 징계권자가 징계의결불요구(서면경고)로 결정한 사건의 단계 안내(2026-12-13, 위원회 단계 안내 대신)
const WARNING_HINT: Record<number, string> = {
  5: '불요구 사유서와 처분사전통지서를 작성하고, 의견제출 기한·제출처를 정리합니다.',
  7: '제출된 의견을 보고 징계권자가 서면경고를 유지할지 철회할지 기록합니다.',
  8: '경고장(별지 제4호)을 작성해 수여합니다. 다음은 10단계 결과 정리입니다.',
};

/** 다음 단계로 가기 전 확인할 항목 대화상자. 2026-12-03 사용자 결정: 남은 항목이 있어도 담당자 판단으로 넘어갈 수 있다
 *  (남은 항목은 예외 진행 기록으로 남고 상단 단계 번호에 표시). 메모는 선택이며 비우면 기본 문구로 기록한다. */
const DEFAULT_REASON = '확인할 항목을 남긴 채 담당자 판단으로 다음 단계 진행';
function ExceptionDialog({ blockers, onCancel, onClose, onSubmit, pending, error }: {
  blockers: RuleResult[]; onCancel: () => void; onClose: () => void; onSubmit: (reason: string) => void; pending: boolean; error: unknown;
}) {
  const [reason, setReason] = useState('');
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => { ref.current?.focus(); }, []);
  return (
    <div className="ov" role="presentation" onKeyDown={(e) => { if (e.key === 'Escape') onClose(); }}>
      <div className="dlg" role="dialog" aria-modal="true" aria-labelledby="ex-title">
        <div className="row" style={{ minHeight: 0, alignItems: 'flex-start' }}>
          <h3 className="tt" id="ex-title" style={{ flex: 1 }}>다음 단계로 가기 전에 확인할 항목 {blockers.length}건</h3>
          <button className="btn plain sm" aria-label="닫기" title="닫기" onClick={onClose} style={{ fontSize: 20, lineHeight: 1, padding: '0 6px' }}>×</button>
        </div>
        <table className="tbl"><tbody>
          {blockers.map((b) => (
            <tr key={b.id}>
              <td className="e-t" style={{ whiteSpace: 'nowrap' }}><span style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}><Warn /> 미충족</span></td>
              <td><b>{b.title}</b> · {b.message}</td>
              <td style={{ whiteSpace: 'nowrap' }}><button className="btn sm" onClick={() => { onCancel(); const r = b.remediation[0]; window.setTimeout(() => focusPath(r?.target ?? '', r?.label ?? b.title), 0); }}>보완하기</button></td>
            </tr>
          ))}
        </tbody></table>
        <p className="nt" style={{ margin: 0 }}>그대로 넘어가도 돼요. 남은 항목은 상단 단계 번호에 <b>확인 {blockers.length}</b>로 표시되고, 나중에 보완하면 표시가 사라져요. 요건이 충족된 것으로 바뀌지는 않아요.</p>
        <div className="f">
          <label htmlFor="ex-reason">넘어가는 사유 메모 (선택, 최대 2,000자)</label>
          <textarea id="ex-reason" className="ti" maxLength={2000} value={reason} placeholder={DEFAULT_REASON}
            onChange={(e) => setReason(e.target.value)} rows={2} />
        </div>
        {error ? <ErrorBanner error={error} /> : null}
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button ref={ref} className="btn pri" disabled={pending} onClick={() => onSubmit(reason.trim() || DEFAULT_REASON)}>확인할 항목을 남기고 다음 단계로</button>
        </div>
      </div>
    </div>
  );
}

/** 하단 진행 영역. 서버의 최신 전이 평가를 받아 진행하거나, 차단 사유와 예외 입력을 보여준다(단순 비활성 버튼 금지). */
export function TransitionFooter({ c, viewing, ev, onShowChecks, registerAdvance }: {
  c: Case; viewing: number; ev: Evaluation | undefined; onShowChecks: () => void;
  /** 단계 마무리 말풍선의 ‘다음 단계로’가 이 푸터의 진행(점검·예외 대화 포함)을 그대로 쓰게 한다. */
  registerAdvance?: (fn: (() => void) | null) => void;
}) {
  const nav = useNavigate();
  const refresh = useRefreshCase(c.id);
  const [dialog, setDialog] = useState<{ ev: Evaluation; blockers: RuleResult[] } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const key = useRef(newKey());
  const goRef = useRef<() => void>(() => undefined);
  const canGo = c.lifecycle === 'active' && viewing === c.current_step && c.current_step < 10;
  useEffect(() => {
    registerAdvance?.(canGo ? () => goRef.current() : null);
    return () => registerAdvance?.(null);
  }, [canGo, registerAdvance]);
  if (c.lifecycle !== 'active') {
    const msg: Record<string, string> = { closed: '종결(보관)된 사건입니다. 진행하려면 재개해 주세요.', suspended: '절차가 중지된 사건입니다. 정보 입력은 할 수 있으며, 재개하면 다음 단계로 진행할 수 있어요.',
      waiting: '회신 대기 중인 사건입니다. 재개하면 다음 단계로 진행할 수 있어요.', transferred: '이송한 사건입니다. 다시 처리해야 하면 재개해 주세요.' };
    return <div className="foot-actions"><p className="nt">{msg[c.lifecycle] ?? '진행 중인 사건이 아닙니다.'}</p></div>;
  }
  if (viewing !== c.current_step || c.current_step >= 10) {
    return (
      <div className="foot-actions">
        <p className="nt">{viewing < c.current_step ? '지난 단계입니다. 정보를 정정하면 영향받는 문서가 재검토 대상으로 표시됩니다.' : '마지막 단계예요. 모든 조치가 끝나면 대화의 ‘사건 종결’로 마무리해요(종결하면 이 사건 자료는 삭제되니 필요하면 먼저 ‘문서 전체 내려받기(zip)’).'}</p>
        {viewing !== c.current_step && <button className="btn" onClick={() => nav(`/cases/${c.id}/steps/${c.current_step}`)}>현재 단계로</button>}
      </div>
    );
  }
  const warn = ev?.needs_confirmation ?? 0;
  // 다음 단계: 이 사건에서 '해당 없음'인 단계(서면경고의 6단계 등)는 건너뛴다 — 백엔드 전이와 같은 판단(lib/route)
  const rt = stepRoute(c);
  let ns = c.current_step + 1;
  while (rt.na.includes(ns) && ns < 10) ns += 1;
  const next = rt.titles[ns] ?? STEP_TITLES[ns - 1];
  const hint = (rt.kind === 'warning' && WARNING_HINT[ns]) || NEXT_HINT[ns];

  async function go(exception?: { reason: string; ev: Evaluation }) {
    setBusy(true);
    setErr(null);
    try {
      const evaluation = exception?.ev ?? (await invoke<Evaluation>('cases.evaluate', { params: { caseId: c.id }, body: { purpose: 'transition', step: c.current_step } })).data;
      if (!exception && evaluation.blockers.length > 0) {
        setDialog({ ev: evaluation, blockers: evaluation.results.filter((r) => evaluation.blockers.includes(r.id)) });
        return;
      }
      const moved = await invoke<{ to_step: number; allegation_snapshot_version?: number | null }>('cases.transition', {
        params: { caseId: c.id },
        idempotencyKey: key.current,
        body: {
          target_step: c.current_step + 1, expected_revision: c.revision, evaluation_id: evaluation.evaluation_id,
          ...(exception ? { exception: { result_ids: evaluation.blockers, reason: exception.reason } } : {}),
        },
      });
      key.current = newKey();
      setDialog(null);
      await refresh();
      // 서버가 건너뛴 단계까지 반영한 실제 다음 단계로 간다(서면경고: 5 → 7)
      nav(`/cases/${c.id}/steps/${moved.data?.to_step ?? ns}`);
    } catch (e) {
      key.current = newKey();
      if (e instanceof ApiError && (e.code === 'EVALUATION_STALE' || e.code === 'REVISION_CONFLICT')) {
        refresh();
        setDialog(null);
      }
      setErr(e);
    } finally { setBusy(false); }
  }

  goRef.current = () => { if (!busy) go(); };
  return (
    <div className="foot-actions">
      {hint && (
        <div className="next-card">
          <BulbIcon />
          <div><b>다음 단계 안내</b>
          <p className="nt" style={{ fontSize: 14 }}>{ns} {next} 단계에서는 {hint}</p></div>
        </div>
      )}
      {warn > 0 ? (
        <div className="row w-t" style={{ minHeight: 24, alignItems: 'flex-start' }}>
          <Warn className="i" /><span style={{ fontSize: 14 }}>확인 필요 {warn}건이 있어도 진행할 수 있으며, 표시는 계속 남습니다.</span>
        </div>
      ) : (
        <div className="row ok-t" style={{ minHeight: 24 }}><Check /><span style={{ fontSize: 14 }}>현재 확인된 진행 제한이 없습니다.</span></div>
      )}
      {err && !dialog ? <ErrorBanner error={err} /> : null}
      <div style={{ display: 'flex', gap: 8 }}>
        <button className="btn pri" style={{ flex: 1 }} disabled={busy} title={hint ? `${ns} ${next} 단계에서는 ${hint}` : undefined} onClick={() => go()}>{next} 단계로</button>
        {warn > 0 && <button className="btn" onClick={onShowChecks}>확인 필요 보기</button>}
      </div>
      {dialog && (
        <ExceptionDialog blockers={dialog.blockers} pending={busy} error={err}
          onCancel={() => { setDialog(null); setErr(null); onShowChecks(); }}
          onClose={() => { setDialog(null); setErr(null); }}
          onSubmit={(reason) => go({ reason, ev: dialog.ev })} />
      )}
    </div>
  );
}
