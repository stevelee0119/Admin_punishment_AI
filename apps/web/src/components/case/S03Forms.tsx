import { useState } from 'react';
import type { Case, Entity } from '../../lib/types';
import { ErrorBanner } from '../ui';
import { fv, toChange, useEntity, useSaveFacts } from './hooks';


const YN = [['unknown', '미확인'], ['yes', '예'], ['no', '아니오']] as const;

function VictimPrefs({ c, p }: { c: Case; p: Entity }) {
  const saved = { statement_intent: fv(p, 'statement_intent') ?? 'unknown', schedule_notice: fv(p, 'schedule_notice') ?? 'unknown', result_notice: fv(p, 'result_notice') ?? 'unknown' };
  const [f, setF] = useState(saved);
  const save = useSaveFacts(c);
  const dirty = JSON.stringify(f) !== JSON.stringify(saved);
  const field = (k: keyof typeof saved, label: string) => (
    <div className="f"><label htmlFor={`${k}-${p.id}`}>{label}</label>
      <select id={`${k}-${p.id}`} className="inp" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })}>
        {YN.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select></div>
  );
  return (
    <div className="card">
      <b>{fv(p, 'alias') ?? `관련자 ${p.position}`}의 의사</b> <span className="nt">실제로 확인한 내용만 저장합니다. 이후 단계에서 다시 묻지 않고 재사용합니다.</span>
      <div className="g3" style={{ marginTop: 6 }}>
        {field('statement_intent', '피해사실 진술 의사')}{field('schedule_notice', '위원회 일정 안내 희망')}{field('result_notice', '결과 통보 요청')}
      </div>
      {save.error ? <ErrorBanner error={save.error} /> : null}
      <div style={{ marginTop: 6 }}><button className="btn pri sm" disabled={!dirty || save.isPending}
        onClick={() => save.mutate((Object.keys(f) as (keyof typeof f)[]).map((k) => toChange(`/parties/${p.id}/${k}`, f[k])))}>저장</button></div>
    </div>
  );
}

export type Col = { key: string; label: string; type?: 'date' | 'select' | 'int'; options?: string[]; max?: number };
const COLL: Record<string, string> = { material: 'materials', award: 'awards', member: 'members', vote: 'votes' };

export function EntityTable({ c, kind, items, cols, title, addLabel }: {
  c: Case; kind: 'material' | 'award' | 'member' | 'vote'; items: Entity[]; title: string; addLabel: string; cols: Col[];
}) {
  const { add, archive } = useEntity(c);
  const coll = COLL[kind];
  return (
    <div>
      <div className="row" style={{ minHeight: 28 }}><b style={{ fontSize: 14 }}>{title}</b><span className="sp" />
        <button className="btn sm" disabled={add.isPending} onClick={() => add.mutate(kind)}>{addLabel}</button></div>
      {items.length > 0 && (
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr>{cols.map((col) => <th key={col.key}>{col.label}</th>)}<th><span className="sr-only">작업</span></th></tr></thead>
          <tbody>{items.map((e) => <EntityRow key={e.id + ':' + Math.max(0, ...Object.values(e.fields).map((x) => x.revision))} c={c} e={e} coll={coll} cols={cols} onRemove={() => archive.mutate(e.id)} />)}</tbody>
        </table></div>
      )}
      {(add.error || archive.error) ? <ErrorBanner error={add.error || archive.error} /> : null}
    </div>
  );
}

function EntityRow({ c, e, coll, cols, onRemove }: { c: Case; e: Entity; coll: string; cols: Col[]; onRemove: () => void }) {
  const saved = Object.fromEntries(cols.map((col) => [col.key, fv(e, col.key) ?? ''])) as Record<string, string>;
  const [f, setF] = useState(saved);
  const save = useSaveFacts(c);
  const dirty = JSON.stringify(f) !== JSON.stringify(saved);
  return (
    <tr>
      {cols.map((col) => (
        <td key={col.key}>
          <label className="sr-only" htmlFor={`${e.id}-${col.key}`}>{col.label}</label>
          {col.type === 'select'
            ? <select id={`${e.id}-${col.key}`} className="inp" style={{ minWidth: 112 }} value={f[col.key]} onChange={(ev) => setF({ ...f, [col.key]: ev.target.value })}>
                <option value="">선택</option>{col.options!.map((o) => <option key={o}>{o}</option>)}</select>
            : <input id={`${e.id}-${col.key}`} className="inp" type={col.type === 'date' ? 'date' : col.type === 'int' ? 'number' : 'text'} min={col.type === 'int' ? 0 : undefined} maxLength={col.max} value={f[col.key]} onChange={(ev) => setF({ ...f, [col.key]: ev.target.value })} />}
        </td>
      ))}
      <td style={{ whiteSpace: 'nowrap' }}>
        <button className="btn sm pri" disabled={!dirty || save.isPending} onClick={() => save.mutate(cols.map((col) => toChange(`/${coll}/${e.id}/${col.key}`, f[col.key])))}>저장</button>{' '}
        <button className="btn sm" onClick={onRemove}>삭제</button>
        {save.error ? <ErrorBanner error={save.error} /> : null}
      </td>
    </tr>
  );
}

export function PrefsWidget({ c }: { c: Case }) {
  const victims = c.parties.filter((p) => fv(p, 'relation') === '피해자');
  return <>{victims.map((p) => <VictimPrefs key={p.id + ':' + Math.max(0, ...Object.values(p.fields).map((x) => x.revision))} c={c} p={p} />)}</>;
}
