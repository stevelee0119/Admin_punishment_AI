import { useEffect, useRef, useState } from 'react';
import { BulbIcon } from '../illustrations';
import { useNavigate } from 'react-router-dom';
import { ApiError, invoke, newKey } from '../../lib/api';
import { STEP_TITLES, type Case, type Evaluation, type RuleResult } from '../../lib/types';
import { Check, Warn } from '../icons';
import { ErrorBanner } from '../ui';
import { useRefreshCase } from './hooks';
import { focusPath } from './SidePanel';

// 화면과 업무흐름 요약 '단계별로 사용자가 얻는 것'
const NEXT_HINT: Record<number, string> = {
  2: '행위별로 확인할 사실과 현장에 있던 사람·목격자를 정리합니다.',
  3: '관련자별 질문 추천, 진술서·상벌 서식, 피해자 의사를 정리합니다.',
  4: '조사 후 바뀐 사실을 반영하고 조사결과보고와 의결요구 여부를 검토합니다.',
  5: '고지·통지 문서와 실제 받은 일시, 투표용지를 준비합니다.',
  6: '위원 구성 확인, 의결 기록, 표결 계산을 정리합니다.',
  7: '심사·승인 절차와 수신처를 안내합니다.',
  8: '처분서·수령증과 피해자 통보를 준비합니다.',
  9: '처분에 맞는 집행 관련 공문 초안과 보낼 곳을 안내합니다.',
  10: '결과보고와 기록 정리를 하고 사건을 종결(보관)합니다.',
};

/** 예외 진행 대화상자 (시안 A, PRD §3.7). 공백 사유 거절, 최대 2,000자, 현재 차단 항목 전체에 연결. */
function ExceptionDialog({ blockers, onCancel, onClose, onSubmit, pending, error }: {
  blockers: RuleResult[]; onCancel: () => void; onClose: () => void; onSubmit: (reason: string) => void; pending: boolean; error: unknown;
}) {
  const [reason, setReason] = useState('');
  const [touched, setTouched] = useState(false);
  const blank = !reason.trim();
  // 업무 흐름 선택·데이터 조건처럼 예외 사유로 넘어갈 수 없는 항목이 있으면 사유 입력란을 보이지 않는다(§2.2).
  const hard = blockers.filter((b) => !b.exception_allowed);
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { ref.current?.focus(); }, []);
  return (
    <div className="ov" role="presentation" onKeyDown={(e) => { if (e.key === 'Escape') onClose(); }}>
      <div className="dlg" role="dialog" aria-modal="true" aria-labelledby="ex-title">
        {/* 2026-12-03 사용자 점검: 닫기 버튼이 없고 '보완하기'·'보완하러 가기'가 겹침 → 오른쪽 위 닫기(×)만 두고 아래 중복 버튼은 뺀다 */}
        <div className="row" style={{ minHeight: 0, alignItems: 'flex-start' }}>
          <h3 className="tt" id="ex-title" style={{ flex: 1 }}>다음 단계로 가기 전에 확인할 항목 {blockers.length}건</h3>
          <button className="btn plain sm" aria-label="닫기" title="닫기" onClick={onClose} style={{ fontSize: 20, lineHeight: 1, padding: '0 6px' }}>×</button>
        </div>
        <table className="tbl"><tbody>
          {blockers.map((b) => (
            <tr key={b.id}>
              <td className="e-t" style={{ whiteSpace: 'nowrap' }}><span style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}><Warn /> 미충족</span></td>
              <td><b>{b.title}</b> · {b.message}</td>
              <td style={{ whiteSpace: 'nowrap' }}><button className="btn sm" onClick={() => { onCancel(); const t = b.remediation[0]?.target; if (t) window.setTimeout(() => focusPath(t), 0); }}>보완하기</button></td>
            </tr>
          ))}
        </tbody></table>
        {hard.length > 0 ? (
          <>
            <div className="banner w"><Warn /><span>위 항목은 예외 사유로 넘어갈 수 없습니다. 항목 옆 ‘보완하기’로 보완한 뒤 다시 진행해 주세요.</span></div>
          </>
        ) : (<>
        <div className="f">
          <label htmlFor="ex-reason">예외 진행 사유 (필수, 최대 2,000자)</label>
          <textarea id="ex-reason" ref={ref} className={'ti' + (touched && blank ? ' er' : '')} maxLength={2000} value={reason}
            aria-invalid={touched && blank} aria-describedby="ex-help" onChange={(e) => setReason(e.target.value)} onBlur={() => setTouched(true)} />
          <span id="ex-help" className={'nt' + (touched && blank ? ' e-t' : '')} style={{ display: 'flex' }}>
            <span style={{ flex: 1 }}>{touched && blank ? '사유를 입력해 주세요. 공백만으로는 저장할 수 없습니다.' : '현재 확인된 사정과 진행이 필요한 이유를 적어 주세요.'}</span>
            <span>{reason.length.toLocaleString()} / 2000</span>
          </span>
        </div>
        <p className="nt">사유를 저장해도 요건이 충족된 것으로 바뀌지는 않으며, 문서 필수값 누락도 그대로 남습니다.</p>
        {error ? <ErrorBanner error={error} /> : null}
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button className="btn pri" disabled={pending} onClick={() => { setTouched(true); if (!blank) onSubmit(reason); }}>사유를 저장하고 다음 단계</button>
        </div>
        </>)}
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
        <p className="nt">{viewing < c.current_step ? '지난 단계입니다. 정보를 정정하면 영향받는 문서가 재검토 대상으로 표시됩니다.' : '마지막 단계예요. 필요한 문서를 저장한 뒤 대화의 ‘결과 정리 완료·종결(보관)’로 마무리할 수 있어요.'}</p>
        {viewing !== c.current_step && <button className="btn" onClick={() => nav(`/cases/${c.id}/steps/${c.current_step}`)}>현재 단계로</button>}
      </div>
    );
  }
  const warn = ev?.needs_confirmation ?? 0;
  const next = STEP_TITLES[c.current_step];
  const hint = NEXT_HINT[c.current_step + 1];

  async function go(exception?: { reason: string; ev: Evaluation }) {
    setBusy(true);
    setErr(null);
    try {
      const evaluation = exception?.ev ?? (await invoke<Evaluation>('cases.evaluate', { params: { caseId: c.id }, body: { purpose: 'transition', step: c.current_step } })).data;
      if (!exception && evaluation.blockers.length > 0) {
        setDialog({ ev: evaluation, blockers: evaluation.results.filter((r) => evaluation.blockers.includes(r.id)) });
        return;
      }
      await invoke('cases.transition', {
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
      nav(`/cases/${c.id}/steps/${c.current_step + 1}`);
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
          <p className="nt" style={{ fontSize: 14 }}>{c.current_step + 1} {next} 단계에서는 {hint}</p></div>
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
        <button className="btn pri" style={{ flex: 1 }} disabled={busy} title={hint ? `${c.current_step + 1} ${next} 단계에서는 ${hint}` : undefined} onClick={() => go()}>{next} 단계로</button>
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
