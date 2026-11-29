import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import type { Case, FieldMeta, GuideItem } from '../../lib/types';
import { Chip, ErrorBanner } from '../ui';
import { Warn } from '../icons';
import { EntityTable } from './S03Forms';
import { fv, toChange, useIdemMutation, useRefreshCase, useSaveFacts } from './hooks';

const DISP = ['강등', '군기교육', '감봉', '휴가단축', '근신', '견책', '불문', '징계하지 않음'];
const RECIPIENT_PURPOSE: Record<string, string> = { recipient_approval: 'approval', recipient_order: 'order', recipient_edu: 'edu', recipient_report: 'report' };

const toInput = (f: FieldMeta, v: string) => (f.type === 'datetime' && v ? v.replace(' ', 'T') : v);
const fromInput = (f: FieldMeta, v: string) => (f.type === 'datetime' && v ? v.replace('T', ' ').slice(0, 16) : v);

/** 서버가 정한 필드 목록으로 그리는 입력 카드(5~10단계). 값 검증은 서버가 한다. */
export function FieldsWidget({ c, item }: { c: Case; item: GuideItem }) {
  const fields = item.fields ?? [];
  const saved = Object.fromEntries(fields.map((f) => [f.key, String(fv({ fields: c.case_fields }, f.key) ?? '')]));
  const [v, setV] = useState<Record<string, string>>(saved);
  const save = useSaveFacts(c);
  const dirty = JSON.stringify(v) !== JSON.stringify(saved);
  return (
    <div className="card">
      {fields.map((f) => (
        <div className="f" key={f.key}>
          <label htmlFor={`ff-${f.key}`}>{f.label}</label>
          {f.type === 'enum' ? (
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }} role="radiogroup" aria-label={f.label} id={`ff-${f.key}`}>
              {f.choices.map((ch) => (
                <button key={ch} type="button" role="radio" aria-checked={v[f.key] === ch} className={'btn sm' + (v[f.key] === ch ? ' pri' : '')}
                  onClick={() => setV({ ...v, [f.key]: v[f.key] === ch ? '' : ch })}>{f.choice_labels[ch] ?? ch}</button>
              ))}
            </div>
          ) : f.type === 'text' && f.max_length > 200 ? (
            <textarea id={`ff-${f.key}`} className="ti" maxLength={f.max_length} value={v[f.key]} onChange={(e) => setV({ ...v, [f.key]: e.target.value })} />
          ) : (
            <input id={`ff-${f.key}`} className="inp" maxLength={f.max_length}
              type={f.type === 'date' ? 'date' : f.type === 'datetime' ? 'datetime-local' : f.type === 'int' ? 'number' : 'text'} min={f.type === 'int' ? 0 : undefined}
              value={toInput(f, v[f.key])} onChange={(e) => setV({ ...v, [f.key]: fromInput(f, e.target.value) })} />
          )}
          {RECIPIENT_PURPOSE[f.key] && <RecipientHint purpose={RECIPIENT_PURPOSE[f.key]} onPick={(d) => setV({ ...v, [f.key]: d })} />}
        </div>
      ))}
      {save.error ? <ErrorBanner error={save.error} /> : null}
      <div><button className="btn pri sm" disabled={!dirty || save.isPending} onClick={() => save.mutate(fields.map((f) => toChange(f.path, v[f.key])))}>저장</button></div>
    </div>
  );
}

/** 수신처 후보: 검증된 부대 매핑이 없으면 '수신처 확인 필요'만 알리고 임의 부대명을 자동 완성하지 않는다(§4.12). */
function RecipientHint({ purpose, onPick }: { purpose: string; onPick: (d: string) => void }) {
  const q = useQuery({ queryKey: ['routes', purpose], queryFn: async () => (await invoke<any>('recipients.routes', { query: { purpose } })).data });
  if (!q.data) return null;
  if (!q.data.routes.length) return <span className="nt w-t" style={{ display: 'inline-flex', gap: 4 }}><Warn />수신처 확인 필요 — 검토된 부대 매핑이 없어 직접 입력해요(설정에서 자주 쓰는 수신처를 등록할 수 있어요).</span>;
  return (
    <span className="nt">후보(설정에서 등록, 검증 전): {q.data.routes.map((r: any) => <button key={r.id} type="button" className="btn plain sm link-btn" onClick={() => onPick(r.destination)}>{r.destination}</button>)}</span>
  );
}

export function MembersWidget({ c }: { c: Case }) {
  return (
    <div className="card">
      <EntityTable c={c} kind="member" items={c.members} title="위원 구성·출석" addLabel="위원 추가"
        cols={[{ key: 'role', label: '역할', type: 'select', options: ['위원장', '위원'] }, { key: 'position', label: '직위', max: 50 },
          { key: 'rank', label: '계급(직급)', max: 20 }, { key: 'member_type', label: '신분', type: 'select', options: ['장교', '준사관', '부사관', '군무원', '민간위원', '기타'] },
          { key: 'gender', label: '성별', type: 'select', options: ['남', '여'] }, { key: 'attendance', label: '출석', type: 'select', options: ['출석', '불참'] },
          { key: 'recusal', label: '제척·기피·회피', type: 'select', options: ['해당 없음', '제척', '기피', '회피', '확인 필요'] }]} />
      <p className="nt" style={{ marginTop: 4 }}>이름은 적지 않아요. 구성·정족수 기준과 제척 사유는 근거 원문으로 확인하며, 프로그램이 적법 여부를 판정하지 않아요.</p>
    </div>
  );
}

type Calc = { id: string; status: string; result: { disposition: string; period: string | null } | null; table: { disposition: string; period: string | null; count: number; cumulative: number }[];
  majority: number; base: number; checks: string[]; warnings: string[]; notice: string };

/** 표결: 의견별 처분·기간·표 수 → 참고 집계(징계령 제14조③) → 사용자가 ‘의결서 초안에 반영’해야 저장. */
export function VoteWidget({ c }: { c: Case }) {
  const refresh = useRefreshCase(c.id);
  const [calc, setCalc] = useState<Calc | null>(null);
  const run = useIdemMutation<void, Calc>('votes.calculate', () => ({ params: { caseId: c.id }, body: { case_revision: c.revision } }), (r) => setCalc(r));
  const accept = useIdemMutation<void, any>('votes.accept', () => ({ params: { caseId: c.id, calcId: calc!.id }, body: { expected_revision: c.revision } }),
    async () => { setCalc(null); await refresh(); });
  const cur = fv({ fields: c.case_fields }, 'decision_disposition');
  return (
    <div className="card">
      <EntityTable c={c} kind="vote" items={c.votes} title="표결 입력(의견별)" addLabel="의견 추가"
        cols={[{ key: 'disposition', label: '처분 종류', type: 'select', options: DISP }, { key: 'period', label: '기간(예: 10일)', max: 20 }, { key: 'count', label: '표 수', type: 'int' }]} />
      <div className="row" style={{ minHeight: 0, gap: 8, marginTop: 6 }}>
        <button className="btn sm" disabled={run.isPending || c.votes.length === 0} onClick={() => run.mutate()}>집계해 보기</button>
        {cur && <span className="nt">현재 의결 결과: <b>{cur} {fv({ fields: c.case_fields }, 'decision_period') ?? ''}</b></span>}
      </div>
      {run.error ? <ErrorBanner error={run.error} /> : null}
      {calc && (
        <div className="check-box" style={{ marginTop: 6 }}>
          <div className="row" style={{ minHeight: 0, gap: 6 }}><Chip tone="w">법무 검토 전 참고 집계</Chip><span className="nt">과반 기준 {calc.majority}표 (출석 {calc.base})</span></div>
          <table className="tbl" style={{ marginTop: 4 }}>
            <thead><tr><th>의견(불리한 순)</th><th>표</th><th>누적</th></tr></thead>
            <tbody>{calc.table.map((r, i) => <tr key={i}><td>{r.disposition} {r.period ?? ''}</td><td>{r.count}</td><td>{r.cumulative}</td></tr>)}</tbody>
          </table>
          {calc.result ? <p style={{ margin: '6px 0 0' }}>집계 결과: <b>{calc.result.disposition} {calc.result.period ?? ''}</b></p> : <p className="w-t">결과를 정하지 못했어요.</p>}
          {[...calc.checks, ...calc.warnings].map((w) => <p key={w} className="nt" style={{ margin: 0 }}>· {w}</p>)}
          <p className="nt" style={{ marginTop: 4 }}>{calc.notice}</p>
          {accept.error ? <ErrorBanner error={accept.error} /> : null}
          {calc.result && <button className="btn pri sm" disabled={accept.isPending} onClick={() => accept.mutate()}>이 결과를 의결서 초안에 반영</button>}
        </div>
      )}
      <DecisionManual c={c} />
    </div>
  );
}

function DecisionManual({ c }: { c: Case }) {
  const [open, setOpen] = useState(false);
  const [d, setD] = useState(fv({ fields: c.case_fields }, 'decision_disposition') ?? '');
  const [p, setP] = useState(fv({ fields: c.case_fields }, 'decision_period') ?? '');
  const save = useSaveFacts(c);
  if (!open) return <button className="btn plain sm link-btn" onClick={() => setOpen(true)}>의결 결과를 직접 입력</button>;
  return (
    <div className="row" style={{ minHeight: 0, gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
      <label className="sr-only" htmlFor="dm-d">의결 결과</label>
      <select id="dm-d" className="inp" value={d} onChange={(e) => setD(e.target.value)}><option value="">선택</option>{DISP.map((x) => <option key={x}>{x}</option>)}</select>
      <label className="sr-only" htmlFor="dm-p">의결 기간</label>
      <input id="dm-p" className="inp" placeholder="기간(예: 10일)" maxLength={20} value={p} onChange={(e) => setP(e.target.value)} />
      <button className="btn pri sm" disabled={!d || save.isPending} onClick={() => save.mutate([toChange('/case/decision_disposition', d), toChange('/case/decision_period', p)])}>저장</button>
      {save.error ? <ErrorBanner error={save.error} /> : null}
    </div>
  );
}

/** 10단계: 결과 정리 완료 → 종결(보관). 삭제는 설정의 별도 기능이다(§12.6). */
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
