import { useState } from 'react';
import type { Case, Entity } from '../../lib/types';
import { Warn } from '../icons';
import { Chip, ErrorBanner } from '../ui';
import { fv, toChange, useEntity, useSaveFacts } from './hooks';

/** S02 조사할 사실 정리 (시안 M, PRD §4.3). */
export function ActCheckCard({ c, act }: { c: Case; act: Entity }) {
  const saved = { narrative: fv(act, 'narrative') ?? '', issue_notes: fv(act, 'issue_notes') ?? '' };
  const [f, setF] = useState(saved);
  const save = useSaveFacts(c);
  const dirty = f.narrative !== saved.narrative || f.issue_notes !== saved.issue_notes;
  const title = fv(act, 'title');
  return (
    <form className="card" onSubmit={(e) => { e.preventDefault(); save.mutate([toChange(`/acts/${act.id}/narrative`, f.narrative), toChange(`/acts/${act.id}/issue_notes`, f.issue_notes)]); }}>
      <b>행위 {act.position}{title ? ` · ${title}` : ''} · 확인하려는 내용</b>
      <div className="g2" style={{ marginTop: 6 }}>
        <div className="f"><label htmlFor={`n-${act.id}`}>확인하려는 내용</label>
          <textarea id={`n-${act.id}`} className="ti" style={{ minHeight: 52 }} maxLength={2000} value={f.narrative} onChange={(e) => setF({ ...f, narrative: e.target.value })} /></div>
        <div className="f"><label htmlFor={`i-${act.id}`}>쟁점 메모 (선택)</label>
          <textarea id={`i-${act.id}`} className="ti" style={{ minHeight: 52 }} maxLength={2000} value={f.issue_notes} onChange={(e) => setF({ ...f, issue_notes: e.target.value })} /></div>
      </div>
      {save.error ? <ErrorBanner error={save.error} /> : null}
      <div style={{ marginTop: 6 }}><button className="btn pri sm" type="submit" disabled={!dirty || save.isPending}>저장</button></div>
    </form>
  );
}

function PartyRow({ c, p }: { c: Case; p: Entity }) {
  const saved = { alias: fv(p, 'alias') ?? '', relation: fv(p, 'relation') ?? '', known_context: fv(p, 'known_context') ?? '', linked: (fv(p, 'linked_act_ids') ?? []) as string[] };
  const [f, setF] = useState(saved);
  const save = useSaveFacts(c);
  const { archive } = useEntity(c);
  const dirty = JSON.stringify(f) !== JSON.stringify(saved);
  const base = `/parties/${p.id}`;
  return (
    <tr>
      <td><label className="sr-only" htmlFor={`pa-${p.id}`}>표기</label>
        <input id={`pa-${p.id}`} className="inp" value={f.alias} maxLength={30} placeholder="예: 피해자 A" onChange={(e) => setF({ ...f, alias: e.target.value })} /></td>
      <td><label className="sr-only" htmlFor={`pr-${p.id}`}>사건과의 관계</label>
        <select id={`pr-${p.id}`} className="inp" value={f.relation} onChange={(e) => setF({ ...f, relation: e.target.value })}>
          <option value="">선택</option><option>피해자</option><option>목격자</option><option>기타</option>
        </select></td>
      <td>
        <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
          <legend className="sr-only">연결 행위</legend>
          {c.acts.map((a) => (
            <label key={a.id} style={{ display: 'flex', gap: 4, alignItems: 'center', fontSize: 14 }}>
              <input type="checkbox" checked={f.linked.includes(a.id)}
                onChange={(e) => setF({ ...f, linked: e.target.checked ? [...f.linked, a.id] : f.linked.filter((x) => x !== a.id) })} />행위 {a.position}
            </label>
          ))}
        </fieldset>
      </td>
      <td><label className="sr-only" htmlFor={`pk-${p.id}`}>알고 있는 내용</label>
        <input id={`pk-${p.id}`} className="inp" value={f.known_context} maxLength={1000} placeholder="선택 입력" onChange={(e) => setF({ ...f, known_context: e.target.value })} /></td>
      <td style={{ whiteSpace: 'nowrap' }}>
        <button className="btn sm pri" disabled={!dirty || save.isPending}
          onClick={() => save.mutate([toChange(`${base}/alias`, f.alias), toChange(`${base}/relation`, f.relation),
            toChange(`${base}/known_context`, f.known_context), toChange(`${base}/linked_act_ids`, f.linked.length ? f.linked : null)])}>저장</button>{' '}
        <button className="btn sm" disabled={archive.isPending} onClick={() => archive.mutate(p.id)}>제외</button>
        {(save.error || archive.error) ? <ErrorBanner error={save.error || archive.error} /> : null}
      </td>
    </tr>
  );
}

export function NarrativeWidget({ c }: { c: Case }) {
  if (c.acts.length === 0) return <p className="nt w-t">1단계에서 행위를 먼저 입력해 주세요.</p>;
  return <>{c.acts.map((a) => <ActCheckCard key={a.id + ':' + (a.fields.narrative?.revision ?? 0)} c={c} act={a} />)}</>;
}

export function PartiesWidget({ c }: { c: Case }) {
  const { add } = useEntity(c);
  const name = fv({ fields: c.subject }, 'name');
  return (
    <section className="card" aria-label="관련자">
      <div className="row" style={{ minHeight: 28 }}>
        <b>관련자</b><span className="sp" />
        <button className="btn sm" disabled={add.isPending} onClick={() => add.mutate('related_party')}>관련자 추가</button>
      </div>
      <div className="tbl-wrap">
        <table className="tbl">
          <thead><tr><th>표기</th><th>관계</th><th>연결 행위</th><th>알고 있는 내용</th><th><span className="sr-only">작업</span></th></tr></thead>
          <tbody>
            <tr><td>{name ?? '대상자'} <span className="nt">(1단계에서 관리)</span></td><td><Chip>혐의자</Chip></td><td>{c.acts.map((a) => `행위 ${a.position}`).join(', ') || '—'}</td><td className="nt">—</td><td /></tr>
            {c.parties.map((p) => <PartyRow key={p.id + ':' + Math.max(0, ...Object.values(p.fields).map((x) => x.revision))} c={c} p={p} />)}
          </tbody>
        </table>
      </div>
      {add.error ? <ErrorBanner error={add.error} /> : null}
      <p className="nt w-t" style={{ marginTop: 4, display: 'flex', gap: 4 }}><Warn />이름·연락처는 입력하지 마세요. 피해자는 ‘피해자 A’처럼 표기합니다. 자동으로 걸러 주지 않으므로 직접 확인해 주세요.</p>
    </section>
  );
}
