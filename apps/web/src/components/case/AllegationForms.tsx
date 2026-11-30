import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import type { Case } from '../../lib/types';
import { Warn } from '../icons';
import { ErrorBanner } from '../ui';
import { fv, toChange, useSaveFacts } from './hooks';

type Ref = { id: string; category: string; duty: string | null; act: string | null; conclusion: string | null; note: string | null };
type Draft = {
  act_id: string; method: 'kanana' | 'template'; text: string; position_text: string; warnings: string[]; references: Ref[]; notice: string;
  parts: { position: string; duty: string; act: string; conclusion: string };
};

function useCategories() {
  return useQuery({
    queryKey: ['allegation-categories'],
    staleTime: Infinity,
    queryFn: async () => (await invoke<{ categories: { category: string }[] }>('allegations.categories')).data.categories.map((x) => x.category),
  });
}

/** 4단계: 징계혐의사실 문안(기재례 구조 ① 직책 ② 의무 ③ 의무위반행위 ④ 결론). */
export function AllegationWidget({ c }: { c: Case }) {
  const cats = useCategories();
  if (c.acts.length === 0) return <p className="nt w-t">1단계에서 행위를 먼저 입력해 주세요.</p>;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <datalist id="allegation-cats">{(cats.data ?? []).map((x) => <option key={x} value={x} />)}</datalist>
      <PositionCard key={'pos:' + (c.case_fields.allegation_position?.revision ?? 0)} c={c} />
      {c.acts.map((a) => (
        <ActAllegationCard key={a.id + ':' + Math.max(0, ...['charge_category', 'duty_basis', 'allegation_text'].map((k) => a.fields[k]?.revision ?? 0))}
          c={c} actId={a.id} />
      ))}
      <p className="nt w-t" style={{ display: 'flex', gap: 4 }}><Warn />의무 근거(법령·조문)는 AI가 만들지 않습니다. 기재례의 의무 문장은 다른 사건의 근거이므로 그대로 옮기지 말고 이 사건에 맞게 확인해 주세요.</p>
    </div>
  );
}

function PositionCard({ c }: { c: Case }) {
  const save = useSaveFacts(c);
  const pos = fv({ fields: c.subject }, 'position');
  const [before, setBefore] = useState<string>(fv({ fields: c.subject }, 'position_at_act') ?? '');
  const [text, setText] = useState<string>(fv({ fields: c.case_fields }, 'allegation_position') ?? '');
  return (
    <section className="card" aria-label="혐의사실 직책 문장">
      <b>① 혐의사실 당시 및 현 직책</b>
      <div className="g2" style={{ marginTop: 6 }}>
        <div className="f"><label>현재 직책</label><input className="inp" value={pos ?? ''} disabled placeholder="1단계 대상자 정보에서 입력" /></div>
        <div className="f"><label htmlFor="pos-before">비위 당시 직책(다를 때만)</label>
          <input id="pos-before" className="inp" maxLength={50} value={before} onChange={(e) => setBefore(e.target.value)} /></div>
      </div>
      <div className="f" style={{ marginTop: 6 }}>
        <label htmlFor="pos-text">직책 문장</label>
        <textarea id="pos-text" className="ti" style={{ minHeight: 44 }} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)}
          placeholder="아래 행위 카드에서 ‘초안 만들기’를 누르면 채워집니다." />
      </div>
      {save.error ? <ErrorBanner error={save.error} /> : null}
      <div><button className="btn pri sm" disabled={save.isPending}
        onClick={() => save.mutate([toChange('/subject/position_at_act', before), toChange('/case/allegation_position', text)])}>저장</button></div>
    </section>
  );
}

function ActAllegationCard({ c, actId }: { c: Case; actId: string }) {
  const act = c.acts.find((a) => a.id === actId)!;
  const save = useSaveFacts(c);
  const [cat, setCat] = useState<string>(fv(act, 'charge_category') ?? '');
  const [duty, setDuty] = useState<string>(fv(act, 'duty_basis') ?? '');
  const [text, setText] = useState<string>(fv(act, 'allegation_text') ?? '');
  const [draft, setDraft] = useState<Draft | null>(null);
  const make = useMutation({
    mutationFn: async (useAi: boolean) =>
      (await invoke<Draft>('allegations.draft', { params: { caseId: c.id, actId }, body: { category: cat, duty_basis: duty, use_ai: useAi } })).data,
    onSuccess: (d) => { setDraft(d); setText(d.text); },
  });
  const posSaved = fv({ fields: c.case_fields }, 'allegation_position');
  const summary = fv(act, 'title') || fv(act, 'content') || '내용 없음';
  const saveAll = () => {
    const ch = [toChange(`/acts/${actId}/charge_category`, cat), toChange(`/acts/${actId}/duty_basis`, duty), toChange(`/acts/${actId}/allegation_text`, text)];
    if (!posSaved && draft?.position_text) ch.push(toChange('/case/allegation_position', draft.position_text));
    save.mutate(ch);
  };
  return (
    <section className="card" aria-label={`행위 ${act.position} 혐의사실 문안`}>
      <b>행위 {act.position}. {summary}</b>
      <div className="f" style={{ marginTop: 6 }}>
        <label htmlFor={`cat-${actId}`}>비위 유형</label>
        <input id={`cat-${actId}`} className="inp" list="allegation-cats" maxLength={100} value={cat} onChange={(e) => setCat(e.target.value)}
          placeholder="예: 품위유지의무위반(언어폭력)" />
        <span className="nt">‘○○의무위반(세부)’ 형식이면 결론 문장을 채워 드려요. 목록에 없으면 직접 적어도 됩니다.</span>
      </div>
      <div className="f" style={{ marginTop: 6 }}>
        <label htmlFor={`duty-${actId}`}>② 의무 근거(관련 법령·조문과 의무 내용)</label>
        <textarea id={`duty-${actId}`} className="ti" style={{ minHeight: 44 }} maxLength={2000} value={duty} onChange={(e) => setDuty(e.target.value)}
          placeholder="예: ○○법 제○조에 따르면 군인은 … 하여서는 아니 된다." />
      </div>
      <div className="row" style={{ gap: 8, marginTop: 6, flexWrap: 'wrap' }}>
        <button className="btn sm" disabled={make.isPending} onClick={() => make.mutate(true)}>{make.isPending ? 'AI가 문안을 정리하는 중…' : '초안 만들기'}</button>
        <button className="btn sm" disabled={make.isPending} onClick={() => make.mutate(false)} title="AI 없이 입력 내용으로 틀만 채웁니다">기본 문안</button>
        {make.isPending && <span className="nt">PC 사양에 따라 수십 초 걸릴 수 있어요.</span>}
      </div>
      {make.error ? <ErrorBanner error={make.error} /> : null}
      {draft && (
        <div className="banner info" style={{ marginTop: 6, flexDirection: 'column', alignItems: 'stretch' }}>
          <div>{draft.method === 'kanana' ? 'Kanana가 행위 문장을 기재례 문체로 정리했고, 원문 사실과 대조해 통과했어요.' : '입력 내용으로 기본 문안을 만들었어요.'} {draft.notice}</div>
          {draft.warnings.length > 0 && <ul style={{ margin: '4px 0 0 16px' }}>{draft.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        </div>
      )}
      <div className="f" style={{ marginTop: 6 }}>
        <label htmlFor={`text-${actId}`}>②~④ 문안(의무 · 의무위반행위 · 결론)</label>
        <textarea id={`text-${actId}`} className="ti" style={{ minHeight: 110 }} maxLength={6000} value={text} onChange={(e) => setText(e.target.value)} />
        <span className="nt">저장한 문안은 혐의사실을 확정(스냅샷)할 때 함께 고정되어 고지서·의결서·처분서에 그대로 쓰입니다. 저장 후에는 혐의사실을 다시 확정해 주세요.</span>
      </div>
      {save.error ? <ErrorBanner error={save.error} /> : null}
      <div><button className="btn pri sm" disabled={save.isPending || !text.trim()} onClick={saveAll}>이 문안 저장</button></div>
      {draft && draft.references.length > 0 && (
        <details style={{ marginTop: 6 }}>
          <summary className="nt">같은 유형 기재례 보기(참고용, {draft.references.length}건)</summary>
          {draft.references.map((r) => (
            <div key={r.id} className="nt" style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>
              <b>{r.category}</b>
              {r.duty && <div>[의무 · 참고만] {r.duty}</div>}
              {r.act && <div>[의무위반행위] {r.act}</div>}
              {r.conclusion && <div>[결론] {r.conclusion}</div>}
              {r.note && <div>[비고] {r.note}</div>}
            </div>
          ))}
        </details>
      )}
    </section>
  );
}
