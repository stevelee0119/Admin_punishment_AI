import type { AdviceItem, Case, DocEntry, Evaluation, RuleResult, StepInfo } from '../../lib/types';
import { FormPreview } from '../forms/FormPreview';
import { Skeleton, StatusLabel } from '../ui';
import { DocumentCard } from './DocumentCard';
import { ApartNotice } from './ApartNotice';
import { CaseStatusPanel } from './LaterForms';
import { PrecedentList } from './Precedents';

// 우측 패널의 탭 셋(대본 §1): 문서 초안 | 할 일 | 근거. 입력 칸이 없으므로 빈 내용은 이동 버튼 없이 글로만 보여 준다.

export function DocsTab({ c, docs, loading, redeliver }: { c: Case; docs: DocEntry[] | undefined; loading: boolean; redeliver?: string[] }) {
  if (loading) return <Skeleton />;
  // 기재 위치 안내 전용 보기(7단계 의결기록: view.guide_only)는 초안이 아니므로 저장·한글 수정·작성 완료가 없다(2026-12-05 사용자 결정)
  const drafts = (docs ?? []).filter((d) => d.available && !d.view?.guide_only);
  return (
    <>
      <ApartNotice title="이미 전달한 문서와 달라졌어요" items={redeliver} />
      <FormPreview c={c} docs={docs ?? []} />
      {drafts.length > 0 && <>
        <b style={{ fontSize: 14, marginTop: 8 }}>파일 저장·한글에서 수정</b>
        {drafts.map((d) => <DocumentCard key={d.type_id} c={c} d={d} plain />)}
        <p className="nt">‘작성 완료’는 앱 초안의 작성 상태이며 결재·교부 완료를 뜻하지 않습니다.</p>
      </>}
    </>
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

const MARK = { done: '☑', todo: '☐', info: 'ℹ' } as const;

export function CheckTab({ briefing, ev }: { briefing?: StepInfo['briefing']; ev: Evaluation | undefined }) {
  return (
    <>
      <b style={{ fontSize: 14 }}>이 단계에서 할 일</b>
      {!briefing ? <Skeleton /> : (
        <ul style={{ margin: 0, paddingLeft: 0, listStyle: 'none', fontSize: 14 }}>
          {briefing.tasks.map((t) => <li key={t.id} data-status={t.status}><span aria-label={{ done: '완료', todo: '할 일', info: '안내' }[t.status]}>{MARK[t.status]}</span> {t.text}</li>)}
        </ul>
      )}
      {ev && <>
        <b style={{ fontSize: 14, marginTop: 6 }}>다음 단계 확인사항</b>
        {ev.results.filter((r) => r.status !== 'not_applicable').map((r) => <RuleRow key={r.id} r={r} />)}
      </>}
    </>

  );
}

export function SourcesTab({ c, ev, advice, precedents }: { c: Case; ev: Evaluation | undefined; advice: AdviceItem[]; precedents?: StepInfo['precedents'] }) {
  const sources = (ev?.results ?? []).flatMap((r) => r.sources.map((s) => ({ ...s, rule: r.title })));
  return (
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

  );
}
