import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import type { Case } from '../../lib/types';
import { ErrorBanner } from '../ui';
import { useIdemMutation, useRefreshCase } from './hooks';



export function CloseCard({ c }: { c: Case }) {
  const refresh = useRefreshCase(c.id);
  const [reason, setReason] = useState('결과 정리 완료');
  const close = useIdemMutation<void, any>('cases.lifecycle', () => ({ params: { caseId: c.id }, body: { action: 'close', reason, expected_revision: c.revision } }), refresh);
  return (
    <div className="card">
      <b>결과 정리 완료·종결(보관)</b>
      <p className="nt">종결은 자료를 보관하는 것이며 삭제가 아니에요. 사건 목록에서 다시 열어 재개할 수 있어요. 앱이 실제 집행·불복 절차가 끝났다고 보증하지는 않아요.</p>
      <div className="f"><label htmlFor="close-reason">종결 사유</label>
        <input id="close-reason" className="inp" maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} /></div>
      {close.error ? <ErrorBanner error={close.error} /> : null}
      <button className="btn pri sm" disabled={!reason.trim() || close.isPending || c.lifecycle !== 'active'} onClick={() => close.mutate()}>종결(보관)</button>
    </div>
  );
}

const ACTIONS: Record<string, { label: string; date: boolean; dest?: boolean; help: string }> = {
  suspend: { label: '절차 중지', date: true, help: '수사 등으로 징계 절차를 멈출 때 사유와 관련 일자를 기록해요. 중지 기간의 기한 반영은 검토된 규칙이 있을 때만 계산해요.' },
  waiting: { label: '회신 대기', date: false, help: '다른 기관의 회신을 기다리는 동안의 상태예요.' },
  transfer: { label: '이송', date: true, dest: true, help: '이송 초안·안내만 제공하고 실제 송부는 하지 않아요.' },
  resume: { label: '재개', date: true, help: '새로 확인한 정보와 재개 일자를 적으면 멈춘 단계에서 이어서 진행해요.' },
};

/** 사건 상태(중지·대기·이송·재개). 이력은 사건 이벤트로 남는다. */
export function LifecycleControl({ c }: { c: Case }) {
  const refresh = useRefreshCase(c.id);
  const [action, setAction] = useState<string | null>(null);
  const [reason, setReason] = useState('');
  const [date, setDate] = useState('');
  const [dest, setDest] = useState('');
  const m = useIdemMutation<void, any>('cases.lifecycle', () => ({ params: { caseId: c.id },
    body: { action, reason, date: date || undefined, destination: dest || undefined, expected_revision: c.revision } }),
    async () => { setAction(null); setReason(''); setDate(''); setDest(''); await refresh(); });
  if (c.lifecycle === 'closed') return null;
  const avail = c.lifecycle === 'active' ? ['suspend', 'waiting', 'transfer'] : ['resume', ...(c.lifecycle !== 'transferred' ? ['transfer'] : [])];
  const a = action ? ACTIONS[action] : null;
  return (
    <div>
      <div className="row" style={{ minHeight: 0, gap: 6, flexWrap: 'wrap' }}>
        {avail.map((k) => <button key={k} className={'btn sm' + (action === k ? ' pri' : '')} onClick={() => setAction(action === k ? null : k)}>{ACTIONS[k].label}</button>)}
      </div>
      {a && (
        <div className="card" style={{ marginTop: 6 }} aria-label={`${a.label} 입력`}>
          <p className="nt" style={{ margin: 0 }}>{a.help}</p>
          <div className="f"><label htmlFor="lc-reason">사유</label><textarea id="lc-reason" className="ti" maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} /></div>
          {a.date && <div className="f"><label htmlFor="lc-date">관련 일자</label><input id="lc-date" className="inp" type="date" value={date} onChange={(e) => setDate(e.target.value)} /></div>}
          {a.dest && <div className="f"><label htmlFor="lc-dest">이송받을 부대·기관</label><input id="lc-dest" className="inp" maxLength={200} value={dest} onChange={(e) => setDest(e.target.value)} /></div>}
          {m.error ? <ErrorBanner error={m.error} /> : null}
          <button className="btn pri sm" disabled={!reason.trim() || (a.date && !date) || (!!a.dest && !dest.trim()) || m.isPending} onClick={() => m.mutate()}>{a.label} 기록</button>
        </div>
      )}
    </div>
  );
}

type CaseEvent = { id: string; event_type: string; label: string | null; step: number | null; date: string | null; reason: string | null; created_at: string };

/** 우측 '근거·안내' 아래: 사건 상태 변경(중지·대기·이송)과 상태·업무 기록. */
export function CaseStatusPanel({ c }: { c: Case }) {
  const q = useQuery({ queryKey: ['events', c.id, c.revision], queryFn: async () => (await invoke<CaseEvent[]>('events.list', { params: { caseId: c.id } })).data });
  return (
    <div className="dc" style={{ marginTop: 8 }}>
      <b style={{ fontSize: 14 }}>사건 상태·기록</b>
      {c.lifecycle === 'active' && <><p className="nt" style={{ margin: '2px 0 6px' }}>수사 등으로 절차를 멈추거나, 회신을 기다리거나, 이송할 때 사유와 일자를 남겨요.</p><LifecycleControl c={c} /></>}
      {(q.data ?? []).length > 0 && (
        <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: 13 }}>
          {q.data!.map((e) => <li key={e.id}>{e.date ?? e.created_at.slice(0, 10)} · {e.label ?? e.event_type}{e.reason ? ` — ${e.reason}` : ''}</li>)}
        </ul>
      )}
    </div>
  );
}
