import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import type { Case, Entity } from '../../lib/types';
import { Chip, ErrorBanner, Skeleton } from '../ui';
import { fv, toChange, useEntity, useSaveFacts } from './hooks';

type Q = { text: string; adopted: boolean; source: 'basic' | 'edited' | 'user' };
type Suggestion = { party_id: string; alias: string; relation: string; linked_acts: { id: string; label: string }[]; questions: Q[]; saved: boolean };

const SOURCE_LABEL = { basic: '기본', edited: '수정', user: '직접 추가' } as const;

/** 관련자별 질문 추천: 채택·수정·제외는 자유이며 조사 답변은 입력하지 않는다(§4.4). */
function PartyQuestions({ c, s }: { c: Case; s: Suggestion }) {
  const [qs, setQs] = useState<Q[]>(s.questions);
  const [editing, setEditing] = useState<number | null>(null);
  const [extra, setExtra] = useState('');
  const save = useSaveFacts(c);
  const dirty = !s.saved || JSON.stringify(qs) !== JSON.stringify(s.questions);
  return (
    <div style={{ marginTop: 8 }}>
      <div className="row" style={{ minHeight: 28 }}>
        <Chip>{s.alias}</Chip><span className="nt">{s.relation}{s.linked_acts.length ? ' · ' + s.linked_acts.map((a) => a.label).join(', ') : ' · 연결 행위 없음'}</span>
        <span className="sp" />
        <button className="btn sm pri" disabled={!dirty || save.isPending} onClick={() => save.mutate([toChange(`/parties/${s.party_id}/questions`, qs)])}>{s.saved ? '저장' : '질문 선택 저장'}</button>
      </div>
      {qs.map((q, i) => (
        <div className="row" key={i} style={{ minHeight: 30, gap: 8 }}>
          <input type="checkbox" checked={q.adopted} aria-label={`사용: ${q.text}`} onChange={(e) => setQs(qs.map((x, j) => (j === i ? { ...x, adopted: e.target.checked } : x)))} />
          {editing === i ? (
            <input className="inp" autoFocus aria-label="질문 수정" value={q.text} maxLength={300}
              onChange={(e) => setQs(qs.map((x, j) => (j === i ? { ...x, text: e.target.value, source: x.source === 'user' ? 'user' : 'edited' } : x)))}
              onBlur={() => setEditing(null)} />
          ) : <span style={{ flex: 1, fontSize: 14 }}>{q.text}</span>}
          <Chip tone={q.source === 'basic' ? 'brand' : 'w'}>{SOURCE_LABEL[q.source]}</Chip>
          <button className="btn sm" onClick={() => setEditing(editing === i ? null : i)}>수정</button>
        </div>
      ))}
      <form className="row" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); if (extra.trim()) { setQs([...qs, { text: extra.trim(), adopted: true, source: 'user' }]); setExtra(''); } }}>
        <label className="sr-only" htmlFor={`qa-${s.party_id}`}>질문 직접 추가</label>
        <input id={`qa-${s.party_id}`} className="inp" placeholder="질문 직접 추가" value={extra} maxLength={300} onChange={(e) => setExtra(e.target.value)} />
        <button className="btn sm" type="submit" disabled={!extra.trim()}>추가</button>
      </form>
      {save.error ? <ErrorBanner error={save.error} /> : null}
    </div>
  );
}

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

export function AwardStatus({ c }: { c: Case }) {
  const cur = fv({ fields: c.case_fields }, 'award_status') ?? 'unknown';
  const save = useSaveFacts(c);
  return (
    <div className="card">
      <b>상벌유무 확인</b>
      <div style={{ display: 'flex', gap: 6, marginTop: 6 }} role="radiogroup" aria-label="상벌유무">
        {([['unknown', '미확인'], ['none', '없음'], ['exists', '있음']] as const).map(([v, l]) => (
          <button key={v} role="radio" aria-checked={cur === v} className={'btn sm' + (cur === v ? ' pri' : '')} disabled={save.isPending}
            onClick={() => save.mutate([toChange('/case/award_status', v)])}>{l}</button>
        ))}
      </div>
      <p className="nt" style={{ marginTop: 4 }}>‘있음’을 고르면 종류·일자·내용 입력 칸이 열립니다. 확인 여부를 담당자 점검 점수로 쓰지 않습니다.</p>
      {save.error ? <ErrorBanner error={save.error} /> : null}
      {cur === 'exists' && (
        <div style={{ marginTop: 6 }}>
          <EntityTable c={c} kind="award" items={c.awards} title="상벌 내역" addLabel="내역 추가"
            cols={[{ key: 'award_type', label: '구분', type: 'select', options: ['상', '벌'] }, { key: 'award_date', label: '일자', type: 'date' }, { key: 'content', label: '내용', max: 500 }]} />
        </div>
      )}
    </div>
  );
}

export function FinalNotes({ c }: { c: Case }) {
  const saved = fv({ fields: c.case_fields }, 'final_notes') ?? '';
  const [t, setT] = useState(saved);
  const save = useSaveFacts(c);
  return (
    <div className="card">
      <div className="f"><label htmlFor="final-notes">마지막 확인사항 (선택 메모)</label>
        <textarea id="final-notes" className="ti" style={{ minHeight: 48 }} maxLength={2000} value={t} onChange={(e) => setT(e.target.value)} /></div>
      <p className="nt">미확인·추가로 확인할 내용을 적는 메모입니다. 조사결과를 판정하지 않습니다.</p>
      {save.error ? <ErrorBanner error={save.error} /> : null}
      <div style={{ marginTop: 6 }}><button className="btn pri sm" disabled={t === saved || save.isPending} onClick={() => save.mutate([toChange('/case/final_notes', t)])}>저장</button></div>
    </div>
  );
}

export function QuestionsWidget({ c }: { c: Case }) {
  const sugg = useQuery({
    queryKey: ['suggest', c.id, c.revision],
    queryFn: async () => (await invoke<Suggestion[]>('investigation.suggest', { params: { caseId: c.id }, body: {} })).data,
  });
  return (
    <div className="card">
      <b>관련자별 질문 추천</b>
      {sugg.isLoading ? <Skeleton /> : sugg.isError ? <ErrorBanner error={sugg.error} /> : sugg.data!.length === 0
        ? <p className="nt">2단계에서 관련자와 관계(피해자·목격자·기타)를 입력하면 질문을 추천합니다.</p>
        : sugg.data!.map((s) => <PartyQuestions key={s.party_id + ':' + c.revision} c={c} s={s} />)}
      <p className="nt" style={{ marginTop: 6 }}>유도 질문과 진술 강요 표현은 쓰지 않습니다. 질문 채택·제외는 자유이며 조사 답변은 앱에 입력하지 않습니다.</p>
    </div>
  );
}

export function PrefsWidget({ c }: { c: Case }) {
  const victims = c.parties.filter((p) => fv(p, 'relation') === '피해자');
  return <>{victims.map((p) => <VictimPrefs key={p.id + ':' + Math.max(0, ...Object.values(p.fields).map((x) => x.revision))} c={c} p={p} />)}</>;
}

export function MaterialsWidget({ c }: { c: Case }) {
  return (
    <div className="card">
      <EntityTable c={c} kind="material" items={c.materials} title="자료 목록 (선택)" addLabel="자료 추가"
        cols={[{ key: 'name', label: '자료 명칭', max: 100 }, { key: 'kind', label: '종류', max: 50 }, { key: 'description', label: '간단한 설명', max: 500 }]} />
      <p className="nt" style={{ marginTop: 4 }}>명칭·종류·간단한 설명만 적습니다. 파일을 올리거나 진술을 비교하지 않습니다.</p>
    </div>
  );
}
