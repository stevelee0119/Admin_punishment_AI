import { useEffect, useRef, useState } from 'react';
import { ApiError, invoke } from '../../lib/api';
import type { Act, Case, Cell } from '../../lib/types';
import { Check, Warn } from '../icons';
import { ErrorBanner } from '../ui';
import { useIdemMutation, useRefreshCase } from './hooks';

export type DraftStatus = (s: 'saving' | 'saved' | 'error', at?: string) => void;
const RANKS = ['이병', '일병', '상병', '병장'];
const val = (c?: Cell) => (c && c.knowledge_state === 'known' ? c.value ?? '' : '');

/** 입력 중 800ms 디바운스로 암호화 저장소에 임시 저장(PRD §3.4). 확정 데이터는 ‘저장’을 눌러야 바뀐다.
 *  - 처음 값과 같으면 저장하지 않는다(개발 모드의 이중 마운트 등으로 빈 임시값이 생기지 않게).
 *  - 임시값에는 만들 당시의 사건 revision과 사용자가 고친 항목(touched)을 함께 둔다. */
function useDraft(caseId: string, widget: string, value: unknown, touched: string[], baseRevision: number, enabled: boolean, onStatus: DraftStatus) {
  const initial = useRef(JSON.stringify(value));
  useEffect(() => {
    if (!enabled || JSON.stringify(value) === initial.current || touched.length === 0) return;
    const t = window.setTimeout(async () => {
      onStatus('saving'); // 실제 저장을 시작할 때만 표시(취소된 디바운스가 '저장 중'으로 남지 않게)
      try {
        const r = await invoke<{ saved_at: string }>('drafts.put', {
          params: { caseId, widget }, body: { step: 1, content: { values: value, touched, base_revision: baseRevision } } });
        onStatus('saved', r.data.saved_at);
      } catch { onStatus('error'); }
    }, 800);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify(value), enabled]);
}

/** 임시값 복원: 같은 사건 revision에서 만든 임시값의 '사용자가 고친 항목'만 되살린다.
 *  확정값이 그 뒤에 바뀌었으면(예: AI 후보 반영) 오래된 임시값으로 덮어쓰지 않는다. */
function restoreDraft<T extends Record<string, string>>(saved: T, draft: any, revision: number): { values: T; touched: string[] } {
  const d = draft?.content;
  if (!d || d.base_revision !== revision || !Array.isArray(d.touched)) return { values: saved, touched: [] };
  const values = { ...saved };
  for (const k of d.touched) if (k in saved && typeof d.values?.[k] === 'string') (values as any)[k] = d.values[k];
  return { values, touched: d.touched.filter((k: string) => k in saved) };
}

function fieldErr(e: unknown, path: string) {
  return e instanceof ApiError && e.fieldErrors.some((f) => f.path === path) ? e.message : null;
}

export function SubjectForm({ c, drafts, onDraft, alwaysOpen = false }: { c: Case; drafts: Record<string, any>; onDraft: DraftStatus; alwaysOpen?: boolean }) {
  const refresh = useRefreshCase(c.id);
  const saved = { name: val(c.subject.name), rank: val(c.subject.rank), unit: val(c.subject.unit),
    position: val(c.subject.position), service_number: val(c.subject.service_number),
    official_number: val(c.case_fields.official_number), numbering_authority: val(c.case_fields.numbering_authority) };
  const restored = restoreDraft(saved, drafts['s01-subject'], c.revision);
  const [f, setFState] = useState<typeof saved>(restored.values);
  const [touched, setTouched] = useState<string[]>(restored.touched);
  const setF = (next: typeof saved) => {
    const changed = (Object.keys(next) as (keyof typeof saved)[]).filter((k) => next[k] !== f[k]);
    setTouched((t) => Array.from(new Set([...t, ...changed])));
    setFState(next);
  };
  const [open, setOpen] = useState(!saved.name);
  useDraft(c.id, 's01-subject', f, touched, c.revision, open || alwaysOpen, onDraft);
  const save = useIdemMutation<void, Case>('cases.patchFacts', () => {
    const changes: any[] = [];
    // 사용자가 이 입력 카드에서 고친 항목만 보낸다(다른 경로로 확정된 값을 빈 값으로 덮어쓰지 않음).
    const add = (path: string, key: keyof typeof saved) => {
      if (touched.includes(key) && f[key] !== saved[key]) changes.push(f[key].trim() ? { path, value: f[key].trim(), knowledge_state: 'known' } : { path, value: null, knowledge_state: 'unknown' });
    };
    add('/subject/name', 'name'); add('/subject/rank', 'rank'); add('/subject/unit', 'unit');
    add('/subject/position', 'position'); add('/subject/service_number', 'service_number');
    add('/case/official_number', 'official_number'); add('/case/numbering_authority', 'numbering_authority');
    return { params: { caseId: c.id }, body: { expected_revision: c.revision, changes } };
  }, async () => { setTouched([]); await refresh(); setOpen(false); });
  const dirty = (Object.keys(saved) as (keyof typeof saved)[]).some((k) => touched.includes(k) && f[k] !== saved[k]);

  if (!open && saved.name && !alwaysOpen) {
    return (
      <div className="card row" style={{ padding: '6px 14px', minHeight: 44 }}>
        <span className="ok-t" style={{ display: 'flex', gap: 4, alignItems: 'center' }}><Check /><b>대상자 저장됨</b></span>
        <span>{[saved.name, saved.unit, saved.rank].filter(Boolean).join(' · ')}</span>
        <span className="sp" />
        <button className="btn sm" data-action="edit-subject" onClick={() => setOpen(true)}>수정</button>
      </div>
    );
  }
  return (
    <form className="card" onSubmit={(e) => { e.preventDefault(); if (dirty) save.mutate(); }} aria-label="대상자 입력">
      <p className="nt">군·신분은 육군 병으로 고정됩니다. 공식 징계번호는 나중에 입력해도 단계를 진행할 수 있습니다.</p>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 140px 1.4fr', gap: 8, marginTop: 6 }}>
        <div className="f"><label htmlFor="s-name">성명</label>
          <input id="s-name" className={'inp' + (fieldErr(save.error, '/subject/name') ? ' er' : '')} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} maxLength={50} /></div>
        <div className="f"><label htmlFor="s-rank">계급</label>
          <select id="s-rank" className="inp" value={f.rank} onChange={(e) => setF({ ...f, rank: e.target.value })}>
            <option value="">아직 입력하지 않음</option>{RANKS.map((r) => <option key={r}>{r}</option>)}
          </select></div>
        <div className="f"><label htmlFor="s-unit">소속</label>
          <input id="s-unit" className="inp" value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value })} maxLength={100} /></div>
      </div>
      <details style={{ marginTop: 8 }}>
        <summary className="nt" style={{ cursor: 'pointer' }}>직책·군번·공식 징계번호 (선택 · 나중에 입력 가능)</summary>
        <div className="g2" style={{ marginTop: 6 }}>
          <div className="f"><label htmlFor="s-pos">직책</label>
            <input id="s-pos" className="inp" value={f.position} onChange={(e) => setF({ ...f, position: e.target.value })} maxLength={50} /></div>
          <div className="f"><label htmlFor="s-sn">군번</label>
            <input id="s-sn" className="inp" value={f.service_number} onChange={(e) => setF({ ...f, service_number: e.target.value })} maxLength={30} /></div>
          <div className="f"><label htmlFor="s-on">공식 징계번호</label>
            <input id="s-on" className="inp" value={f.official_number} onChange={(e) => setF({ ...f, official_number: e.target.value })} maxLength={50} /></div>
          <div className="f"><label htmlFor="s-na">번호 부여기관</label>
            <input id="s-na" className="inp" value={f.numbering_authority} onChange={(e) => setF({ ...f, numbering_authority: e.target.value })} maxLength={100} /></div>
        </div>
      </details>
      {save.error ? <div style={{ marginTop: 6 }}><ErrorBanner error={save.error} onRetry={() => save.mutate()} /></div> : null}
      <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
        <button className="btn pri" type="submit" disabled={!dirty || save.isPending}>사건정보를 저장할게요</button>
        {saved.name && !alwaysOpen && <button className="btn" type="button" onClick={() => { setFState(saved); setTouched([]); setOpen(false); }}>취소</button>}
      </div>
    </form>
  );
}

type ActDraft = { title: string; charge_name: string; content: string; location: string; date_mode: string; date_exact: string; date_start: string; date_end: string; date_text: string };
const ACT_KEYS: (keyof ActDraft)[] = ['title', 'charge_name', 'content', 'location', 'date_mode', 'date_exact', 'date_start', 'date_end', 'date_text'];

function ActCard({ c, act, drafts, onDraft }: { c: Case; act: Act; drafts: Record<string, any>; onDraft: DraftStatus }) {
  const refresh = useRefreshCase(c.id);
  const saved = Object.fromEntries(ACT_KEYS.map((k) => [k, val(act.fields[k])])) as ActDraft;
  const restored = restoreDraft(saved, drafts[`s01-act-${act.id}`], c.revision);
  const [f, setFState] = useState<ActDraft>(restored.values);
  const [touched, setTouched] = useState<string[]>(restored.touched);
  const setF = (next: ActDraft) => {
    const changed = ACT_KEYS.filter((k) => next[k] !== f[k]);
    setTouched((t) => Array.from(new Set([...t, ...changed])));
    setFState(next);
  };
  useDraft(c.id, `s01-act-${act.id}`, f, touched, c.revision, true, onDraft);
  const dirty = ACT_KEYS.some((k) => touched.includes(k) && f[k] !== saved[k]);
  const save = useIdemMutation<void, Case>('cases.patchFacts', () => ({
    params: { caseId: c.id },
    body: {
      expected_revision: c.revision,
      changes: ACT_KEYS.filter((k) => touched.includes(k) && f[k] !== saved[k]).map((k) => (f[k].trim()
        ? { path: `/acts/${act.id}/${k}`, value: f[k].trim(), knowledge_state: 'known' }
        : { path: `/acts/${act.id}/${k}`, value: null, knowledge_state: 'unknown' })),
    },
  }), async () => { setTouched([]); await refresh(); });
  const archive = useIdemMutation<void, Case>('entities.archive', () => ({ params: { caseId: c.id, entityId: act.id }, body: { expected_revision: c.revision } }), refresh);
  const set = (k: keyof ActDraft) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const id = (k: string) => `a-${act.id}-${k}`;
  return (
    <form className="dc" onSubmit={(e) => { e.preventDefault(); if (dirty) save.mutate(); }} aria-label={`행위 ${act.position}`} id={`act-${act.id}`}>
      <div className="row" style={{ minHeight: 26 }}>
        <b>행위 {act.position}</b>
        {!dirty && saved.date_mode ? <span className="nt ok-t" style={{ display: 'flex', gap: 4, alignItems: 'center' }}><Check />저장됨</span> : dirty ? <span className="nt w-t">저장 전</span> : null}
        <span className="sp" />
        <button type="button" className="btn sm" disabled={archive.isPending} onClick={() => archive.mutate()}>제외</button>
      </div>
      <div className="g2">
        <div className="f"><label htmlFor={id('title')}>행위명</label><input id={id('title')} className="inp" value={f.title} onChange={set('title')} maxLength={100} /></div>
        <div className="f"><label htmlFor={id('loc')}>장소</label><input id={id('loc')} className="inp" value={f.location} onChange={set('location')} maxLength={200} /></div>
      </div>
      <div className="f"><label htmlFor={id('content')}>행위 내용</label>
        <textarea id={id('content')} className="ti" style={{ minHeight: 52 }} value={f.content} onChange={set('content')} maxLength={4000} /></div>
      <div style={{ display: 'grid', gridTemplateColumns: '170px 1fr', gap: 8, alignItems: 'end' }}>
        <div className="f"><label htmlFor={id('mode')}>일자</label>
          <select id={id('mode')} className="inp" value={f.date_mode} onChange={set('date_mode')}>
            <option value="">아직 입력하지 않음</option>
            <option value="exact">단일일</option><option value="range">기간</option>
            <option value="free_text">자유 서술</option><option value="unknown">모름</option>
          </select></div>
        {f.date_mode === 'exact' && <div className="f"><label htmlFor={id('de')}>행위일</label><input id={id('de')} type="date" className="inp" value={f.date_exact} onChange={set('date_exact')} /></div>}
        {f.date_mode === 'range' && (
          <div style={{ display: 'flex', gap: 8 }}>
            <div className="f" style={{ flex: 1 }}><label htmlFor={id('ds')}>시작일</label><input id={id('ds')} type="date" className="inp" value={f.date_start} onChange={set('date_start')} /></div>
            <div className="f" style={{ flex: 1 }}><label htmlFor={id('dn')}>종료일</label><input id={id('dn')} type="date" className="inp" value={f.date_end} onChange={set('date_end')} /></div>
          </div>
        )}
        {f.date_mode === 'free_text' && <div className="f"><label htmlFor={id('dt')}>날짜 원문</label><input id={id('dt')} className="inp" value={f.date_text} onChange={set('date_text')} placeholder="예: 3월 초순 무렵" maxLength={200} /></div>}
        {f.date_mode === 'unknown' && <p className="nt w-t" style={{ display: 'flex', gap: 4 }}><Warn />일자를 모르면 시효는 ‘확인 필요’로 표시됩니다.</p>}
      </div>
      {f.date_mode === 'free_text' && <p className="nt">자유 서술 날짜는 원문을 그대로 보존하며, 계산할 수 없으면 시효를 ‘확인 필요’로 둡니다.</p>}
      {save.error ? <ErrorBanner error={save.error} onRetry={() => save.mutate()} /> : null}
      {archive.error ? <ErrorBanner error={archive.error} /> : null}
      <div><button className="btn pri sm" type="submit" disabled={!dirty || save.isPending}>행위 {act.position} 저장</button></div>
    </form>
  );
}

export function ActsForm({ c, drafts, onDraft, title = '징계혐의사실을 행위별로 입력해 주세요.' }: { c: Case; drafts: Record<string, any>; onDraft: DraftStatus; title?: string }) {
  const refresh = useRefreshCase(c.id);
  const add = useIdemMutation<void, { entity_id: string }>('entities.add', () => ({ params: { caseId: c.id }, body: { kind: 'act', expected_revision: c.revision } }), refresh);
  return (
    <section className="card" aria-label="징계혐의사실">
      <div className="row" style={{ minHeight: 28 }}>
        <b>{title}</b>
        <span className="sp" />
        <button className="btn sm" disabled={add.isPending} onClick={() => add.mutate()}>행위 추가</button>
      </div>
      <p className="nt">여러 행위를 하나의 일자·시효로 묶지 않습니다. 모르는 값은 비워 두면 ‘미입력’으로 남습니다.</p>
      {add.error ? <ErrorBanner error={add.error} /> : null}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 6 }}>
        {c.acts.length === 0 && <p className="nt">아직 입력한 행위가 없습니다. 아래 입력창에 문장으로 적거나 ‘행위 추가’를 누르세요.</p>}
        {/* 확인 카드 반영 등으로 확정값이 바뀌면 카드를 새 값으로 다시 연다. */}
        {c.acts.map((a) => (
          <ActCard key={a.id + ':' + Math.max(0, ...Object.values(a.fields).map((x) => x.revision))} c={c} act={a} drafts={drafts} onDraft={onDraft} />
        ))}
      </div>
    </section>
  );
}

/** 수사·감사 관련 통보 (훈령 제23조, 징계령 제8조, 별지 제5호의2).
 *  '현재 확인된 통보 없음'은 미입력과 구분해 저장한다(§2.3). */
export function NoticeWidget({ c }: { c: Case }) {
  const cf = c.case_fields;
  const k = (n: string) => (cf[n]?.knowledge_state === 'known' ? cf[n].value ?? '' : '');
  const saved = { kind: k('notice_kind'), agency: k('notice_agency'), date: k('notice_date'), no: k('notice_case_no'), decision: k('proceed_decision'), memo: k('investigation_notice') };
  const [f, setF] = useState(saved);
  const refresh = useRefreshCase(c.id);
  const save = useIdemMutation<any[], Case>('cases.patchFacts', (changes) => ({ params: { caseId: c.id }, body: { expected_revision: c.revision, changes } }), refresh);
  const ch = (path: string, v: string) => (v.trim() ? { path, value: v.trim(), knowledge_state: 'known' } : { path, value: null, knowledge_state: 'unknown' });
  const dirty = JSON.stringify(f) !== JSON.stringify(saved);
  return (
    <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'grid', gridTemplateColumns: '150px 1fr 160px 1fr', gap: 8 }}>
        <div className="f"><label htmlFor="n-kind">통보 구분</label>
          <select id="n-kind" className="inp" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
            <option value="">선택</option><option>수사기관</option><option>감사원</option><option>기타</option></select></div>
        <div className="f"><label htmlFor="n-agency">통보기관</label><input id="n-agency" className="inp" maxLength={100} value={f.agency} onChange={(e) => setF({ ...f, agency: e.target.value })} /></div>
        <div className="f"><label htmlFor="n-date">통보일자</label><input id="n-date" type="date" className="inp" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></div>
        <div className="f"><label htmlFor="n-no">사건번호</label><input id="n-no" className="inp" maxLength={100} value={f.no} onChange={(e) => setF({ ...f, no: e.target.value })} /></div>
      </div>
      {f.kind === '수사기관' && (
        <div className="f"><span className="lb">징계 절차 진행 여부 (징계권자 결정)</span>
          <div style={{ display: 'flex', gap: 8 }} role="radiogroup" aria-label="징계 절차 진행 여부">
            {([['proceed', '징계 절차 진행'], ['not_proceed', '수사 종료 통보까지 진행하지 않음']] as const).map(([v, l]) => (
              <button key={v} type="button" role="radio" aria-checked={f.decision === v} className={'btn sm' + (f.decision === v ? ' pri' : '')} onClick={() => setF({ ...f, decision: v })}>{l}</button>
            ))}
          </div></div>
      )}
      <div className="f"><label htmlFor="s-inv">메모 (선택)</label>
        <textarea id="s-inv" className="ti" style={{ minHeight: 44 }} value={f.memo} onChange={(e) => setF({ ...f, memo: e.target.value })} maxLength={2000} /></div>
      {save.error ? <ErrorBanner error={save.error} /> : null}
      <div style={{ display: 'flex', gap: 8 }}>
        <button className="btn pri sm" disabled={!dirty || !f.kind || save.isPending} onClick={() => save.mutate([
          ch('/case/notice_kind', f.kind), ch('/case/notice_agency', f.agency), ch('/case/notice_date', f.date), ch('/case/notice_case_no', f.no),
          ch('/case/proceed_decision', f.kind === '수사기관' ? f.decision : ''), ch('/case/investigation_notice', f.memo)])}>저장</button>
        <button className="btn sm" disabled={save.isPending} onClick={() => save.mutate([{ path: '/case/investigation_notice', value: null, knowledge_state: 'explicitly_none' }])}>현재 확인된 통보 없음</button>
      </div>
    </div>
  );
}
