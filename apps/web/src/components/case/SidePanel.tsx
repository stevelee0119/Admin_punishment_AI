import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, invoke } from '../../lib/api';
import { useUi } from '../../lib/store';
import type { AdviceItem, Case, DocEntry, Evaluation, RuleResult, StepInfo } from '../../lib/types';
import { Warn } from '../icons';
import { Chip, ErrorBanner, Skeleton, StatusLabel, reviewLabel } from '../ui';
import { useIdemMutation } from './hooks';
import { CaseStatusPanel } from './LaterForms';
import { FormPreview } from '../forms/FormPreview';

export function focusPath(path: string) {
  // 누락 항목을 누르면 해당 입력 칸으로 이동(PRD §3.7).
  const m = /^\/acts\/([0-9a-f-]{36})\/(\w+)$/.exec(path);
  let el: HTMLElement | null = null;
  if (path.startsWith('/subject/') || path.startsWith('/case/')) {
    const id = path.startsWith('/case/') ? { official_number: 's-on', numbering_authority: 's-na', investigation_notice: 's-inv' }[path.split('/')[2]] : 's-' + path.split('/')[2];
    if (id && !document.getElementById(id)) document.querySelector<HTMLButtonElement>('[data-action="edit-subject"]')?.click();
    window.setTimeout(() => { const t = id ? document.getElementById(id) : null; t?.scrollIntoView({ block: 'center' }); t?.focus(); }, 0);
    useUi.getState().setDrawer(false);
    return;
  } else if (m) {
    const key = { date_mode: 'mode', title: 'title', content: 'content', location: 'loc' }[m[2]] ?? m[2];
    el = document.getElementById(`a-${m[1]}-${key}`) ?? document.getElementById(`act-${m[1]}`);
  } else if (path === 'allegation_snapshot' || path === '/case/referral_decision') {
    el = document.getElementById(path === 'allegation_snapshot' ? 'allegation-snapshot' : 'referral-decision');
  } else if (path.startsWith('/case/')) {
    el = document.getElementById('cf-' + path.split('/')[2]) ?? document.getElementById('final-notes');
  } else if (/^\/(parties|materials|awards)\//.test(path)) {
    const [, coll, id, key] = path.split('/');
    el = document.getElementById(coll === 'parties' ? `pa-${id}` : `${id}-${key}`);
  } else if (path === 'acts') {
    el = document.querySelector('[aria-label="징계혐의사실"] .btn');
  }
  if (el) { el.scrollIntoView({ block: 'center' }); el.focus(); }
  useUi.getState().setDrawer(false);
}

function PreviewDialog({ versionId, onClose }: { versionId: string; onClose: () => void }) {
  const q = useQuery({ queryKey: ['preview', versionId], queryFn: async () => (await invoke<any>('documents.preview', { params: { versionId } })).data });
  const data = q.data;
  const err = q.error;
  return (
    <div className="ov" role="presentation" onClick={onClose}>
      <div className="dlg" role="dialog" aria-modal="true" aria-label="내용 확인" onClick={(e) => e.stopPropagation()}>
        <h3 className="tt">내용 확인 {data ? `· ${data.title} v${data.version_no}` : ''}</h3>
        {err ? <ErrorBanner error={err} /> : !data ? <Skeleton /> : (
          <>
            <p className="nt">{data.notice}</p>
            {data.origin === 'development_sample' && <div className="banner w"><Warn />개발용 예시 서식입니다. 공식 서식이 아닙니다.</div>}
            <table className="tbl"><tbody>
              {data.items.map((it: any) => (
                <tr key={it.label}><td style={{ width: 140 }}>{it.label}</td>
                  <td style={{ whiteSpace: 'pre-wrap' }}>{Array.isArray(it.value) ? it.value.join('\n') : it.value}</td></tr>
              ))}
            </tbody></table>
            {data.missing.length > 0 && <p className="nt w-t">필수 누락: {data.missing.map((m: any) => m.label).join(', ')}</p>}
          </>
        )}
        <div style={{ display: 'flex', justifyContent: 'flex-end' }}><button className="btn" onClick={onClose} autoFocus>닫기</button></div>
      </div>
    </div>
  );
}

function DocumentCard({ c, d, plain = false }: { c: Case; d: DocEntry; plain?: boolean }) {
  const qc = useQueryClient();
  const v = d.latest_version;
  const [preview, setPreview] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const done = () => Promise.all([qc.invalidateQueries({ queryKey: ['step', c.id] }), qc.invalidateQueries({ queryKey: ['case', c.id] })]);
  const create = useIdemMutation<void, any>('documents.create', () => ({ params: { caseId: c.id }, body: { type_id: d.type_id, expected_revision: c.revision } }), done);
  const exp = useIdemMutation<void, any>('documents.export', () => ({ params: { versionId: v!.id }, body: {} }),
    (r) => setNote(`저장했습니다: ${r.file_name}. ${r.notice}`));
  const complete = useIdemMutation<void, any>('documents.complete', () => ({ params: { versionId: v!.id }, body: { expected_revision: c.revision, acknowledged: true } }), done);
  const [openErr, setOpenErr] = useState<unknown>(null);
  async function openInHangul() {
    setOpenErr(null);
    try {
      const r = await exp.mutateAsync();
      await invoke('documents.open', { params: { exportId: r.export_id } });
    } catch (e) {
      if (e instanceof ApiError && e.code === 'OPEN_UNAVAILABLE') setNote(e.message);
      else setOpenErr(e);
    }
  }
  const publicForm = useIdemMutation<void, any>('publicForms.export', () => ({ params: { caseId: c.id, formId: d.public_form! }, body: {} }),
    (r) => setNote(`${r.file_name} 저장. ${r.notice}`));
  if (!d.available) {
    return (
      <div className="dc compact" style={{ opacity: 0.85 }}>
        <span className="hw" aria-label="HWPX 문서">HWPX</span><b style={{ fontSize: 14 }}>{d.type_id} {d.title}</b><span className="sp" />
        <Chip tone="w">{d.optional ? '조건부' : '해당 시'}</Chip>
        <span className="nt" style={{ flexBasis: '100%' }}>{d.unavailable_reason}</span>
      </div>
    );
  }
  const missing = v ? v.missing.length : d.missing_now.length;
  const statusChip = !v ? <Chip>초안 전</Chip>
    : v.status === 'completed' ? <Chip tone="ok">작성 완료 v{v.version_no}</Chip>
    : <Chip tone="w">초안 v{v.version_no}</Chip>;
  const formLabel = d.origin === 'development_sample' ? '개발용 예시 양식'
    : d.origin === 'attachment' ? '붙임 · 공식 양식 없음(기재례 형식)'
    : d.form_kind === 'official' ? '공식 서식' : '업무 보조 양식';
  return (
    <div className="dc">
      <div className="row" style={{ minHeight: 26 }}>
        <span className="hw" aria-label="HWPX 문서">HWPX</span><b>{d.type_id} {d.title}</b>{d.optional && <Chip>선택</Chip>}<span className="sp" />{statusChip}
      </div>
      <p className="nt">
        {missing ? `필수 누락 ${missing}` : '필수 누락 없음'} · {formLabel} · {reviewLabel(d.review_state)}
        {v?.review_required && <> · <span className="w-t">현재 정보와 달라 재검토 필요</span></>}
      </p>
      {(create.error || exp.error || complete.error || openErr) ? <ErrorBanner error={create.error || exp.error || complete.error || openErr} /> : null}
      {note && <p className="nt">{note}</p>}
      {d.public_form && (
        <div className="row" style={{ minHeight: 0, gap: 6 }}>
          <span className="nt" style={{ flex: 1 }}>공개 원본 서식 후보: {d.public_form.replace('ADM_3084:', '국방부 훈령 ')} (법무 검토 전)</span>
          <button className="btn sm" disabled={publicForm.isPending} onClick={() => publicForm.mutate()}>빈 원본 서식 저장</button>
        </div>
      )}
      {publicForm.error ? <ErrorBanner error={publicForm.error} /> : null}
      {!v ? (
        <div><button className="btn pri sm" disabled={create.isPending} onClick={() => create.mutate()}>초안 만들기</button></div>
      ) : (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <button className="btn sm" onClick={() => setPreview(true)}>내용 확인</button>
          <button className="btn sm" disabled={exp.isPending} onClick={() => exp.mutate()}>HWPX 저장</button>
          <button className="btn sm" onClick={openInHangul}>한글로 열기</button>
          <button className="btn sm" disabled={create.isPending} onClick={() => create.mutate()}>새 버전</button>
          {v.status !== 'completed' && (
            <button className="btn sm" disabled={complete.isPending} onClick={() => complete.mutate()} title="필수값·서식 검토 상태·최신성을 서버에서 확인합니다">작성 완료</button>
          )}
        </div>
      )}
      {missing > 0 && (
        <ul className="nt" style={{ margin: 0, paddingLeft: 18 }}>
          {(v ? v.missing : d.missing_now).slice(0, 5).map((m) => (
            <li key={m.path}>{plain ? m.label : <button className="btn plain sm" style={{ padding: 0, minHeight: 0 }} onClick={() => focusPath(m.path)}>{m.label}</button>}</li>
          ))}
        </ul>
      )}
      {preview && v && <PreviewDialog versionId={v.id} onClose={() => setPreview(false)} />}
    </div>
  );
}

function RuleRow({ r }: { r: RuleResult }) {
  return (
    <div className="row" style={{ alignItems: 'flex-start' }}>
      <StatusLabel status={r.status} />
      <span style={{ fontSize: 14 }}>
        <b>{r.title}</b> — {r.message}
        {r.category === 'legal' && r.review_state !== 'reviewed' && <span className="nt"> (법무 검토 전 규칙)</span>}
      </span>
    </div>
  );
}

function HistoryList({ c }: { c: Case }) {
  const [open, setOpen] = useState(false);
  const q = useQuery({
    queryKey: ['history', c.id, c.revision], enabled: open,
    queryFn: async () => (await invoke<any[]>('cases.history', { params: { caseId: c.id } })).data,
  });
  const show = (v: any, st: string | null) => (st && st !== 'known' ? ({ unknown: '모름', explicitly_none: '없음', created: '새로 만듦', unset: '지움' } as Record<string, string>)[st] ?? st
    : Array.isArray(v) ? v.join(', ') : v == null ? '—' : String(v));
  return (
    <details onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} style={{ marginTop: 6 }}>
      <summary style={{ cursor: 'pointer', fontWeight: 700, fontSize: 14 }}>변경 이력</summary>
      {q.isLoading ? <Skeleton /> : q.isError ? <ErrorBanner error={q.error} /> : (q.data ?? []).length === 0 ? <p className="nt">아직 바뀐 내용이 없어요.</p> : (
        <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 13 }}>
          {(q.data ?? []).map((h) => (
            <li key={h.id}>{h.label} {h.old_state ? `${show(h.old_value, h.old_state)} → ` : ''}{show(h.new_value, h.new_state)}
              <span className="nt"> · {new Date(h.created_at).toLocaleString('ko-KR')}{String(h.message_id).startsWith('undo:') ? ' · 되돌림' : ''}</span></li>
          ))}
        </ul>
      )}
    </details>
  );
}

/** 1~4단계 대화 화면의 우측(대본 §1): 문서 초안 | 할 일 | 근거. 입력 칸이 없으므로 빈 내용은 이동 버튼 없이 글로만 보여 준다. */
function DialoguePanelBody({ c, docs, docsLoading, ev, tab, advice, briefing }: {
  c: Case; docs: DocEntry[] | undefined; docsLoading: boolean; ev: Evaluation | undefined; tab: 'docs' | 'check' | 'src';
  advice: AdviceItem[]; briefing?: StepInfo['briefing'];
}) {
  const mark = { done: '☑', todo: '☐', info: 'ℹ' } as const;
  const sources = (ev?.results ?? []).flatMap((r) => r.sources.map((s) => ({ ...s, rule: r.title })));
  return (
    <>
      {tab === 'docs' && (docsLoading ? <Skeleton /> : (
        <>
          <FormPreview c={c} docs={docs ?? []} />
          {(docs ?? []).filter((d) => d.available).length > 0 && <b style={{ fontSize: 14, marginTop: 8 }}>저장·한글로 열기</b>}
          {(docs ?? []).filter((d) => d.available).map((d) => <DocumentCard key={d.type_id} c={c} d={d} plain />)}
          <p className="nt">‘작성 완료’는 앱 초안의 작성 상태이며 결재·교부 완료를 뜻하지 않습니다.</p>
        </>
      ))}
      {tab === 'check' && (
        <>
          <b style={{ fontSize: 14 }}>이 단계에서 할 일</b>
          {!briefing ? <Skeleton /> : (
            <ul style={{ margin: 0, paddingLeft: 0, listStyle: 'none', fontSize: 14 }}>
              {briefing.tasks.map((t) => <li key={t.id} data-status={t.status}><span aria-label={{ done: '완료', todo: '할 일', info: '안내' }[t.status]}>{mark[t.status]}</span> {t.text}</li>)}
            </ul>
          )}
          {ev && <>
            <b style={{ fontSize: 14, marginTop: 6 }}>다음 단계 확인사항</b>
            {ev.results.filter((r) => r.status !== 'not_applicable').map((r) => <RuleRow key={r.id} r={r} />)}
          </>}
          <HistoryList c={c} />
        </>
      )}
      {tab === 'src' && (
        <>
          {advice.length === 0 && sources.length === 0 && <p className="nt">아직 보여 드릴 근거가 없어요. 대화가 진행되면 유의사항과 함께 조문 원문이 여기에 모여요.</p>}
          {advice.map((a) => (
            <details key={a.id} className="dc" open={a.level === 'caution'}>
              <summary style={{ cursor: 'pointer' }}><span className={a.level === 'caution' ? 'w-t' : ''} style={{ fontWeight: 700, fontSize: 14 }}>{a.title}</span></summary>
              <p style={{ margin: '4px 0', fontSize: 14 }}>{a.text}</p>
              {a.sources.map((s) => (
                <div key={s.id} style={{ marginTop: 4 }}>
                  <div className="nt"><b>{s.document_name} {s.article_locator}{s.title ? `(${s.title})` : ''}</b> · <Chip tone="w">{reviewLabel(s.review_state)}</Chip></div>
                  <div className="quote" style={{ maxHeight: 120, fontSize: 13 }}>{s.snippet}</div>
                </div>
              ))}
            </details>
          ))}
          {sources.map((s) => (
            <div key={s.rule + s.id} className="dc">
              <div className="row" style={{ minHeight: 24 }}><b style={{ fontSize: 14 }}>{s.document_name} {s.article_locator} {s.title && `(${s.title})`}</b><span className="sp" /><Chip tone="w">{reviewLabel(s.review_state)}</Chip></div>
              <p className="nt">관련 점검: {s.rule}</p>
              <div className="quote" style={{ maxHeight: 160 }}>{s.snippet}</div>
            </div>
          ))}
          <CaseStatusPanel c={c} />
        </>
      )}
    </>
  );
}

export function SidePanel({ c, docs, docsLoading, ev, tab, setTab, footer, advice = [], mode = 'guided', briefing }: {
  c: Case; docs: DocEntry[] | undefined; docsLoading: boolean; ev: Evaluation | undefined; advice?: AdviceItem[];
  tab: 'docs' | 'check' | 'src'; setTab: (t: 'docs' | 'check' | 'src') => void; footer: React.ReactNode;
  mode?: 'dialogue' | 'guided'; briefing?: StepInfo['briefing'];
}) {
  const open = useUi((s) => s.drawerOpen);
  const setDrawer = useUi((s) => s.setDrawer);
  const checkCount = ev ? ev.results.filter((r) => r.status === 'fail' || r.status === 'needs_confirmation').length : 0;
  const docMissing = (docs ?? []).flatMap((d) => (d.latest_version ? d.latest_version.missing : d.missing_now).map((m) => ({ ...m, doc: d.title })));
  const sources = (ev?.results ?? []).flatMap((r) => r.sources.map((s) => ({ ...s, rule: r.title })));
  return (
    <aside className={'rp card' + (open ? ' open' : '')} aria-label="문서·점검·근거">
      <div className="row" style={{ minHeight: 0 }}>
        <div className="tabs" role="tablist" style={{ flex: 1 }}>
          <button className="tab" role="tab" aria-selected={tab === 'docs'} onClick={() => setTab('docs')}>문서 초안</button>
          <button className="tab" role="tab" aria-selected={tab === 'check'} onClick={() => setTab('check')}>{mode === 'dialogue' ? '할 일' : `유의사항${advice.length + checkCount ? ` ${advice.length + checkCount}` : ''}`}</button>
          <button className="tab" role="tab" aria-selected={tab === 'src'} onClick={() => setTab('src')}>{mode === 'dialogue' ? '근거' : '근거·안내'}</button>
        </div>
        <button className="btn sm rp-close" aria-label="패널 닫기" onClick={() => setDrawer(false)}>닫기</button>
      </div>
      <div className="scroll">
        {mode === 'dialogue' && <DialoguePanelBody c={c} docs={docs} docsLoading={docsLoading} ev={ev} tab={tab} advice={advice} briefing={briefing} />}
        {mode === 'guided' && tab === 'docs' && (docsLoading ? <Skeleton /> : (
          <>
            <FormPreview c={c} docs={docs ?? []} />
            {(docs ?? []).filter((d) => d.available).length > 0 && <b style={{ fontSize: 14, marginTop: 8 }}>저장·한글로 열기</b>}
            {(docs ?? []).filter((d) => d.available).map((d) => <DocumentCard key={d.type_id} c={c} d={d} />)}
            <p className="nt">‘작성 완료’는 앱 초안의 작성 상태이며 결재·교부 완료를 뜻하지 않습니다.</p>
          </>
        ))}
        {mode === 'guided' && tab === 'check' && (!ev ? <Skeleton /> : (
          <>
            <b style={{ fontSize: 14 }}>이 단계의 유의사항</b>
            {advice.length === 0 ? <p className="nt">이 단계에 등록된 유의사항이 없습니다.</p> : advice.map((a) => (
              <details key={a.id} className="dc" open={a.level === 'caution'}>
                <summary style={{ cursor: 'pointer' }}>
                  <span className={a.level === 'caution' ? 'w-t' : ''} style={{ fontWeight: 700, fontSize: 14 }}>{a.title}</span>
                </summary>
                <p style={{ margin: '4px 0', fontSize: 14 }}>{a.text}</p>
                {a.sources.map((s) => (
                  <div key={s.id} style={{ marginTop: 4 }}>
                    <div className="nt"><b>{s.document_name} {s.article_locator}{s.title ? `(${s.title})` : ''}</b> · <Chip tone="w">{reviewLabel(s.review_state)}</Chip></div>
                    <div className="quote" style={{ maxHeight: 120, fontSize: 13 }}>{s.snippet}</div>
                  </div>
                ))}
              </details>
            ))}
            <b style={{ fontSize: 14, marginTop: 6 }}>문서에 필요한 정보</b>
            {docMissing.length === 0 ? <p className="nt">누락된 필수 입력이 없습니다.</p> : (
              <ul style={{ margin: 0, paddingLeft: 18, fontSize: 14 }}>
                {docMissing.map((m) => (
                  <li key={m.doc + m.path}><button className="btn plain sm" style={{ padding: 0, minHeight: 0 }} onClick={() => focusPath(m.path)}>{m.label}</button> <span className="nt">({m.doc})</span></li>
                ))}
              </ul>
            )}
            <b style={{ fontSize: 14, marginTop: 6 }}>다음 단계 확인사항</b>
            {ev.results.filter((r) => r.status !== 'not_applicable').map((r) => <RuleRow key={r.id} r={r} />)}
          </>
        ))}
        {mode === 'guided' && tab === 'src' && (!ev ? <Skeleton /> : sources.length === 0 ? (
          <p className="nt w-t" style={{ display: 'flex', gap: 4 }}><Warn />근거 확인 필요 — 이 단계 점검에 연결된 원문이 없습니다.</p>
        ) : sources.map((s) => (
          <div key={s.rule + s.id} className="dc">
            <div className="row" style={{ minHeight: 24 }}><b style={{ fontSize: 14 }}>{s.document_name} {s.article_locator} {s.title && `(${s.title})`}</b><span className="sp" /><Chip tone="w">{reviewLabel(s.review_state)}</Chip></div>
            <p className="nt">관련 점검: {s.rule} · 시행 {s.effective_from ?? '자료 기준일 참조'} · 수집 {s.retrieved_at}</p>
            <div className="quote" style={{ maxHeight: 160 }}>{s.snippet}</div>
          </div>
        )))}
        {mode === 'guided' && tab === 'src' && <CaseStatusPanel c={c} />}
      </div>
      {footer}
    </aside>
  );
}
