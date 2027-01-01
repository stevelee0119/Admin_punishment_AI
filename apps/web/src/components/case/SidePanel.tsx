import { watchHangul } from './useHangulSync';
import { PrecedentList } from './Precedents';
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError } from '../../lib/api';
import { useUi } from '../../lib/store';
import type { AdviceItem, Case, DocEntry, Evaluation, RuleResult, StepInfo } from '../../lib/types';
import { Chip, ErrorBanner, Skeleton, StatusLabel } from '../ui';
import { useIdemMutation } from './hooks';
import { CaseStatusPanel } from './LaterForms';
import { FormPreview } from '../forms/FormPreview';
import { ChecklistIcon, DocIcon, GuideIcon } from '../illustrations';
import { Check } from '../icons';

export function focusPath(path: string, label?: string) {
  // 빠진 항목·확인할 항목을 누르면 대화 입력창으로 간다(모든 값은 대화로 넣는다).
  // 예전 입력 카드의 칸 id를 찾던 코드는 그 카드가 없어진 뒤 아무 일도 하지 않았다(2026-12-15 외부 감사).
  useUi.getState().setDrawer(false);
  if (label) useUi.getState().setFillHint(label);
  window.setTimeout(() => {
    const t = document.getElementById('dialogue-input');
    if (t) { t.scrollIntoView?.({ block: 'nearest' }); (t as HTMLTextAreaElement).focus(); }
  }, 0);
  void path;
}

export function MismatchNotice({ items, pending, onAccept }: { items: string[]; pending: boolean; onAccept: () => void }) {
  return (
    <div className="proc-warn" role="alert">
      <b>작성 완료 전에 확인해 주세요</b>
      <ul style={{ margin: '4px 0', paddingLeft: 18 }}>{items.map((t) => <li key={t}>{t}</li>)}</ul>
      <p style={{ margin: '0 0 6px' }}>대화나 한글에서 고친 뒤 다시 ‘작성 완료’를 누르거나, 확인한 내용이면 그대로 완료하세요.</p>
      <button type="button" className="btn sm" disabled={pending} onClick={onAccept}>그대로 작성 완료</button>
    </div>
  );
}

function DocumentCard({ c, d, plain = false }: { c: Case; d: DocEntry; plain?: boolean }) {
  const qc = useQueryClient();
  const v = d.latest_version;
  const [note, setNote] = useState<string | null>(null);
  const done = () => Promise.all([qc.invalidateQueries({ queryKey: ['step', c.id] }), qc.invalidateQueries({ queryKey: ['case', c.id] })]);
  // 2026-12-05 사용자 결정: '초안 만들기' 버튼을 없앤다(우측 미리보기가 이미 초안). 파일 저장·한글에서 수정·작성 완료는
  // 고정된 판(버전)이 필요하므로, 아직 판이 없으면 누를 때 먼저 현재 사건 정보로 판을 만든 뒤 이어서 실행한다.
  const create = useIdemMutation<void, any>('documents.create', () => ({ params: { caseId: c.id }, body: { type_id: d.type_id, expected_revision: c.revision } }), done);
  const exp = useIdemMutation<string, any>('documents.export', (id) => ({ params: { versionId: id }, body: {} }),
    (r) => setNote(`저장했습니다: ${r.file_name}. ${r.notice}`));
  const complete = useIdemMutation<{ id: string; accept?: boolean }, any>('documents.complete', ({ id, accept }) => ({ params: { versionId: id }, body: { expected_revision: c.revision, acknowledged: true, ...(accept ? { accept_mismatch: true } : {}) } }),
    (r) => { if (r?.allegation_snapshot_version) setNote(`작성 완료했습니다. 이 내용으로 혐의사실 v${r.allegation_snapshot_version}을 확정했어요.`); return done(); });
  // 한글에서 수정(옛 이름 '한글로 열기'): 저장 위치를 묻지 않고 현재 초안을 열기용 사본(새 이름)으로 만들어 설치된 한컴 한글로 연다(main이 OS 기본 연결 프로그램 사용).
  const openHangul = useIdemMutation<string, any>('documents.openInHangul', (id) => ({ params: { versionId: id }, body: {} }),
    (r) => { watchHangul(c.id); setNote(`한글에서 열었습니다: ${r.file_name}. ${r.notice ?? ''}`); });
  const withVersion = async (run: (id: string) => unknown) => {
    setNote(null);
    try {
      // 판이 없거나 사건 정보가 바뀐 뒤의 옛 판이면 지금 사건 정보로 새 판을 만들어 쓴다(우측 미리보기와 같은 내용).
      // 그래서 따로 누르던 '수정 내용 반영' 버튼은 지웠다(2026-12-12 사용자 요청: 한글 저장 반영과 기능 중복).
      const stale = !v || v.review_required || v.case_revision !== c.revision;
      const id = stale ? (await create.mutateAsync()).id : v.id;
      run(id);
    } catch { /* 오류는 create.error로 보인다 */ }
  };
  const openErr = openHangul.error instanceof ApiError && openHangul.error.code === 'OPEN_UNAVAILABLE' ? null : openHangul.error;
  const mismatch = complete.error instanceof ApiError && complete.error.code === 'MISMATCH_UNRESOLVED' ? (complete.error.details.mismatches as string[] ?? [complete.error.message]) : null;
  const completeErr = mismatch ? null : complete.error;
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
  const statusChip = !v ? <Chip>초안</Chip>
    : v.status === 'completed' ? <Chip tone="ok">작성 완료 v{v.version_no}</Chip>
    : <Chip tone="w">초안 v{v.version_no}</Chip>;
  return (
    <div className="dc">
      <div className="row" style={{ minHeight: 26 }}>
        <span className="hw" aria-label="HWPX 문서">HWPX</span><b>{d.type_id} {d.title}</b>{d.optional && <Chip>선택</Chip>}<span className="sp" />{statusChip}
      </div>
      {/* 서식 설명 줄('필수 누락 없음 · 붙임 「…」 — … · 검토 전 원문')은 2026-12-12 사용자 요청으로 지움. 빈 내용은 아래 목록, 재검토는 그대로 알림 */}
      {/* 공식 서식이 아닌 문서는 그 사실만 짧게 남긴다(지침: 공식 서식이 없으면 '공식 서식 아님' 표시) */}
      {(d.origin === 'development_sample' || d.origin === 'pending_form') && <p className="nt">{d.origin === 'development_sample' ? '개발용 예시 · 공식 서식 아님' : '공식 서식 아님'}</p>}
      {v?.review_required && <p className="nt"><span className="w-t">현재 정보와 달라 재검토 필요</span></p>}
      {(create.error || exp.error || completeErr || openErr) ? <ErrorBanner error={create.error || exp.error || completeErr || openErr} /> : null}
      {/* 직접 고친 글과 사건 정보가 다르면 작성 완료 때 반드시 알린다(2027-01-01 사용자 결정). 확인했으면 그대로 완료할 수 있다 */}
      {mismatch && <MismatchNotice items={mismatch} pending={complete.isPending || create.isPending} onAccept={() => withVersion((id) => complete.mutate({ id, accept: true }))} />}
      {note && <p className="nt">{note}</p>}
      {openHangul.error instanceof ApiError && openHangul.error.code === 'OPEN_UNAVAILABLE' ? <p className="nt">{openHangul.error.message}</p> : null}
      {publicForm.error ? <ErrorBanner error={publicForm.error} /> : null}
      {(
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {/* 2026-12-04 사용자 요청: 버튼 이름을 하는 일에 맞춤(HWPX 저장→파일 저장, 한글로 열기→한글에서 수정). '수정 내용 반영'은 2026-12-12 삭제(위 withVersion이 새 판을 만듦) */}
          <button className="btn sm" disabled={exp.isPending || create.isPending} title="저장 위치와 파일 이름을 골라 HWPX 파일로 저장합니다" onClick={() => withVersion((id) => exp.mutate(id))}>파일 저장</button>
          <button className="btn sm" disabled={openHangul.isPending || create.isPending} title="현재 초안을 한컴 한글로 엽니다. 한글에서 고친 뒤 저장(Ctrl+S)하면 우측 초안과 이후 단계 문서에 반영돼요" onClick={() => withVersion((id) => openHangul.mutate(id))}>한글에서 수정</button>
          {/* 2026-12-03 사용자 요청: 작성 완료 여부를 버튼 모양으로 구분(완료 전: 강조 버튼, 완료: 초록 확인 표시) */}
          {v && v.status === 'completed' && !v.review_required ? (
            <span className="btn sm done-b" role="status" aria-label="작성 완료됨"><Check /> 작성 완료됨</span>
          ) : (
            <button className="btn pri sm" disabled={complete.isPending || create.isPending} onClick={() => withVersion((id) => complete.mutate({ id }))} title="빈 내용·최신 여부를 확인한 뒤 작성 완료로 표시합니다">작성 완료</button>
          )}
          {/* 2026-12-05: 육군규정 서식 대기 문서(진술서·진술조서 등)도 빈 문서를 저장할 수 있게(공식 서식 아님 표시 포함) */}
          {d.public_form && (d.origin === 'pending_form'
            ? <button className="btn sm" disabled={publicForm.isPending} title="육군규정 서식을 받기 전의 빈 문서(공식 서식 아님)를 HWPX로 저장합니다" onClick={() => publicForm.mutate()}>빈 서식 저장</button>
            : <button className="btn sm" disabled={publicForm.isPending} title={`빈 원본 서식: ${d.form_label ?? d.title}`} onClick={() => publicForm.mutate()}>빈 원본 서식 저장</button>)}
        </div>
      )}
      {missing > 0 && (
        <ul className="nt" style={{ margin: 0, paddingLeft: 18 }}>
          {(v ? v.missing : d.missing_now).slice(0, 5).map((m) => (
            <li key={m.path}>{plain ? m.label : <button className="btn plain sm" style={{ padding: 0, minHeight: 0 }} onClick={() => focusPath(m.path, m.label)}>{m.label}</button>}</li>
          ))}
        </ul>
      )}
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
        {r.category === 'legal' && r.review_state === 'reviewed' && <span className="nt"> (법무 검토 기준 2026-12-31)</span>}
      </span>
    </div>
  );
}

// '할 일' 탭의 변경 이력은 지움(2026-12-14 사용자 요청). 변경 기록 자체(되돌리기·재검토 표시)는 서버에 그대로 남는다.

/** 1~4단계 대화 화면의 우측(대본 §1): 문서 초안 | 할 일 | 근거. 입력 칸이 없으므로 빈 내용은 이동 버튼 없이 글로만 보여 준다. */
function DialoguePanelBody({ c, docs, docsLoading, ev, tab, advice, briefing, precedents }: {
  c: Case; docs: DocEntry[] | undefined; docsLoading: boolean; ev: Evaluation | undefined; tab: 'docs' | 'check' | 'src';
  advice: AdviceItem[]; briefing?: StepInfo['briefing']; precedents?: StepInfo['precedents'];
}) {
  const mark = { done: '☑', todo: '☐', info: 'ℹ' } as const;
  const sources = (ev?.results ?? []).flatMap((r) => r.sources.map((s) => ({ ...s, rule: r.title })));
  return (
    <>
      {tab === 'docs' && (docsLoading ? <Skeleton /> : (
        <>
          <FormPreview c={c} docs={docs ?? []} />
          {/* 기재 위치 안내 전용 보기(7단계 의결기록: view.guide_only)는 초안이 아니므로 저장·한글 수정·작성 완료가 없다(2026-12-05 사용자 결정) */}
          {(() => {
            const drafts = (docs ?? []).filter((d) => d.available && !d.view?.guide_only);
            return drafts.length > 0 && <>
              <b style={{ fontSize: 14, marginTop: 8 }}>파일 저장·한글에서 수정</b>
              {drafts.map((d) => <DocumentCard key={d.type_id} c={c} d={d} plain />)}
              <p className="nt">‘작성 완료’는 앱 초안의 작성 상태이며 결재·교부 완료를 뜻하지 않습니다.</p>
            </>;
          })()}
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
        </>
      )}
      {tab === 'src' && (
        <>
          {advice.length === 0 && sources.length === 0 && !precedents?.items.length && <p className="nt">아직 보여 드릴 근거가 없어요. 대화가 진행되면 유의사항과 함께 조문 원문이 여기에 모여요.</p>}
          {/* 조문 옆 '검토 전 원문' 표시는 지움(2026-12-14 사용자 요청: 법령·훈령 원문 그 자체를 보는 것이라 별도 검토가 필요하지 않음) */}
          {advice.map((a) => (
            <details key={a.id} className="dc" open={a.level === 'caution'}>
              <summary style={{ cursor: 'pointer' }}><span className={a.level === 'caution' ? 'w-t' : ''} style={{ fontWeight: 700, fontSize: 14 }}>{a.title}</span></summary>
              <p style={{ margin: '4px 0', fontSize: 14 }}>{a.text}</p>
              {a.sources.map((s) => (
                <div key={s.id} style={{ marginTop: 4 }}>
                  <div className="nt"><b>{s.document_name} {s.article_locator}{s.title ? `(${s.title})` : ''}</b></div>
                  <div className="quote" style={{ maxHeight: 120, fontSize: 13 }}>{s.snippet}</div>
                </div>
              ))}
            </details>
          ))}
          {sources.map((s) => (
            <div key={s.rule + s.id} className="dc">
              <div className="row" style={{ minHeight: 24 }}><b style={{ fontSize: 14 }}>{s.document_name} {s.article_locator} {s.title && `(${s.title})`}</b></div>
              <p className="nt">관련 점검: {s.rule}</p>
              <div className="quote" style={{ maxHeight: 160 }}>{s.snippet}</div>
            </div>
          ))}
          {precedents && <PrecedentList label={precedents.label} notice={precedents.notice} items={precedents.items} />}
          <CaseStatusPanel c={c} />
        </>
      )}
    </>
  );
}


export function SidePanel({ c, docs, docsLoading, ev, tab, setTab, footer, advice = [], briefing, precedents }: {
  c: Case; docs: DocEntry[] | undefined; docsLoading: boolean; ev: Evaluation | undefined; advice?: AdviceItem[];
  tab: 'docs' | 'check' | 'src'; setTab: (t: 'docs' | 'check' | 'src') => void; footer: React.ReactNode;
  briefing?: StepInfo['briefing']; precedents?: StepInfo['precedents'];
}) {
  const open = useUi((s) => s.drawerOpen);
  const setDrawer = useUi((s) => s.setDrawer);
  // 아래 서식 단추와 같은 수(조건이 맞지 않아 이 사건에 쓰지 않는 서식은 세지 않음, 2026-12-13 사용자 지적: 3건인데 '서식 5종')
  const usableDocs = (docs ?? []).filter((d) => d.available).length;
  const todoCount =(briefing?.tasks ?? []).filter((t: any) => t.status === 'todo').length + (ev?.needs_confirmation ?? 0);
  return (
    <aside className={'rp card' + (open ? ' open' : '')} aria-label="문서·점검·근거">
      <div className="row" style={{ minHeight: 0 }}>
        {/* 2026-12-02 사용자 의견: 단조로운 글자 탭 대신 색·그림이 있는 카드형 탭(문서=청람, 할 일=호박색, 근거=청록) */}
        <div className="tabs rp-tabs" role="tablist" style={{ flex: 1 }}>
          <button className="tab rt docs" role="tab" aria-selected={tab === 'docs'} onClick={() => setTab('docs')}>
            <span className="rt-ic" aria-hidden="true"><DocIcon /></span>
            <span className="rt-t"><b>문서 초안</b><small>{usableDocs ? `서식 ${usableDocs}종` : '이 단계 서식'}</small></span>
          </button>
          <button className="tab rt check" role="tab" aria-selected={tab === 'check'} onClick={() => setTab('check')}>
            <span className="rt-ic" aria-hidden="true"><ChecklistIcon /></span>
            <span className="rt-t"><b>할 일</b><small>{todoCount > 0 ? `${todoCount}건 남음` : '모두 확인'}</small></span>
            {todoCount > 0 && <span className="cnt" aria-label={`${todoCount}건`}>{todoCount}</span>}
          </button>
          <button className="tab rt src" role="tab" aria-selected={tab === 'src'} onClick={() => setTab('src')}>
            <span className="rt-ic" aria-hidden="true"><GuideIcon /></span>
            <span className="rt-t"><b>근거</b><small>{advice.length > 0 ? `유의사항 ${advice.length}건` : '법령·유의사항'}</small></span>
            {advice.length > 0 && <span className="cnt" aria-label={`${advice.length}건`}>{advice.length}</span>}
          </button>
        </div>
        <button className="btn sm rp-close" aria-label="패널 닫기" onClick={() => setDrawer(false)}>닫기</button>
      </div>
      <div className={'scroll' + (tab === 'docs' ? '' : ' rp-plex')}>
        <DialoguePanelBody c={c} docs={docs} docsLoading={docsLoading} ev={ev} tab={tab} advice={advice} briefing={briefing} precedents={precedents} />
      </div>
      {footer}
    </aside>
  );
}
