import { useState } from 'react';
import type { Case } from '../../lib/types';
import { Check, Warn } from '../icons';
import { ErrorBanner } from '../ui';
import type { DraftStatus } from './S01Forms';
import { fv, toChange, useIdemMutation, useRefreshCase, useSaveFacts } from './hooks';

export function TextCard({ c, field, label, help, rows = 3, max = 4000 }: { c: Case; field: string; label: string; help?: string; rows?: number; max?: number }) {
  const saved = fv({ fields: c.case_fields }, field) ?? '';
  const [t, setT] = useState(saved);
  const save = useSaveFacts(c);
  return (
    <div className="f">
      <label htmlFor={`cf-${field}`}>{label}</label>
      <textarea id={`cf-${field}`} className="ti" style={{ minHeight: rows * 22 }} maxLength={max} value={t} onChange={(e) => setT(e.target.value)} />
      {help && <span className="nt">{help}</span>}
      {save.error ? <ErrorBanner error={save.error} /> : null}
      <div><button className="btn pri sm" disabled={t === saved || save.isPending} onClick={() => save.mutate([toChange(`/case/${field}`, t)])}>저장</button></div>
    </div>
  );
}

export function Snapshot({ c }: { c: Case }) {
  const refresh = useRefreshCase(c.id);
  const snap = c.allegation_snapshot;
  const make = useIdemMutation<void, any>('allegations.snapshot', () => ({ params: { caseId: c.id }, body: { expected_revision: c.revision } }), refresh);
  return (
    <div className="card" id="allegation-snapshot" tabIndex={-1}>
      <div className="row" style={{ minHeight: 28 }}>
        <b>혐의사실 확정</b><span className="sp" />
        <button className="btn sm pri" disabled={make.isPending || c.acts.length === 0 || !!snap?.is_current} onClick={() => make.mutate()}>
          {snap ? `현재 내용으로 다시 확정 (v${snap.version + 1})` : '현재 혐의사실 확정 (v1)'}
        </button>
      </div>
      {snap?.is_current
        ? <p className="nt ok-t" style={{ display: 'flex', gap: 4 }}><Check />v{snap.version} 확정됨 ({snap.confirmed_at.slice(0, 10)}). 고지·의결·처분 문서에서 같은 사실을 그대로 사용합니다.</p>
        : snap
          ? <p className="nt w-t" style={{ display: 'flex', gap: 4 }}><Warn />v{snap.version} 확정 뒤 행위 내용이 바뀌었습니다. 의결요구로 진행하려면 다시 확정해 주세요.</p>
          : <p className="nt">의결요구로 진행하기 전에 현재 행위 목록을 혐의사실 버전으로 확정합니다. 이전 버전과 수정 이력은 보관됩니다.</p>}
      {make.error ? <ErrorBanner error={make.error} /> : null}
    </div>
  );
}

export function Decision({ c }: { c: Case }) {
  const cur = fv({ fields: c.case_fields }, 'referral_decision');
  const save = useSaveFacts(c);
  const refresh = useRefreshCase(c.id);
  const [closeReason, setCloseReason] = useState('징계의결 불요구로 종결');
  const close = useIdemMutation<void, any>('cases.lifecycle', () => ({ params: { caseId: c.id }, body: { action: 'close', reason: closeReason, expected_revision: c.revision } }), refresh);
  return (
    <div className="card" id="referral-decision">
      <b>징계의결요구 검토</b>
      <div style={{ display: 'flex', gap: 8, marginTop: 6, flexWrap: 'wrap' }} role="radiogroup" aria-label="징계의결요구 검토">
        {([['request', '의결요구 절차로 진행'], ['not_required', '징계의결 불필요 검토']] as const).map(([v, l]) => (
          <button key={v} role="radio" aria-checked={cur === v} className={'btn' + (cur === v ? ' pri' : '')} disabled={save.isPending}
            onClick={() => save.mutate([toChange('/case/referral_decision', v)])}>{l}</button>
        ))}
      </div>
      {save.error ? <ErrorBanner error={save.error} /> : null}
      {cur === 'not_required' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 8 }}>
          <TextCard c={c} field="not_required_reason" label="의결불요구 사유" max={2000}
            help="예시는 판단 참고일 뿐 법적으로 허용되는 사유를 확정하지 않습니다. 특별한 사유 없이 의결요구해야 하는 사건인지에 관한 규칙은 법무 검토 전입니다." />
          <div className="banner info">불요구로 정하면 5~10단계를 거치지 않고 종결(보관)할 수 있습니다. 종결 전에 오른쪽 ‘문서 초안’에서 사유서를 저장하세요. 종결해도 자료는 삭제되지 않고 사건 목록에서 다시 열 수 있습니다.</div>
          <div className="row" style={{ gap: 8 }}>
            <label className="sr-only" htmlFor="close-reason">종결 사유</label>
            <input id="close-reason" className="inp" value={closeReason} maxLength={2000} onChange={(e) => setCloseReason(e.target.value)} />
            <button className="btn dg" disabled={close.isPending || !closeReason.trim()} onClick={() => close.mutate()}>종결(보관)</button>
          </div>
          {close.error ? <ErrorBanner error={close.error} /> : null}
        </div>
      )}
    </div>
  );
}

export function ChangeWidget({ c, onChanged }: { c: Case; onChanged?: () => void }) {
  const change = fv({ fields: c.case_fields }, 'allegation_change');
  const save = useSaveFacts(c);
  return (
    <div className="card">
      <div style={{ display: 'flex', gap: 8 }} role="radiogroup" aria-label="혐의사실 변경 여부">
        {([['none', '변경 없음'], ['changed', '변경 있음']] as const).map(([v, l]) => (
          <button key={v} role="radio" aria-checked={change === v} className={'btn sm' + (change === v ? ' pri' : '')} disabled={save.isPending}
            onClick={() => save.mutate([toChange('/case/allegation_change', v)], { onSuccess: () => { if (v === 'changed') onChanged?.(); } })}>{l}</button>
        ))}
      </div>
      <p className="nt" style={{ marginTop: 4 }}>사용자가 바꾼 내용만 반영합니다. 프로그램이 사실을 인정하거나 배척하지 않습니다.</p>
      {save.error ? <ErrorBanner error={save.error} /> : null}
    </div>
  );
}

export function ScheduleWidget({ c }: { c: Case }) {
  return (
    <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div className="g2">
        <TextCard c={c} field="schedule_note" label="일정 현황 (선택)" rows={2} max={1000} />
        <TextCard c={c} field="leave_note" label="휴가 현황 (선택)" rows={2} max={1000} />
      </div>
      <p className="nt">입력하지 않아도 진행할 수 있으며, 집행 여건 정리표는 처분 종류를 정하는 근거로 쓰지 않습니다.</p>
    </div>
  );
}

export function DecisionWidget({ c }: { c: Case }) {
  const d = fv({ fields: c.case_fields }, 'referral_decision');
  return (
    <>
      <Decision c={c} />
      {d === 'request' && <Snapshot c={c} />}
    </>
  );
}

export type { DraftStatus };
