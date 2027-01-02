import { PolishProgress } from '../components/dialogue/PolishProgress';
import { useHangulSync } from '../components/case/useHangulSync';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Navigate, useParams } from 'react-router-dom';
import { useUi } from '../lib/store';
import { CaseHeader } from '../components/case/CaseHeader';
import { StepProgress } from '../components/case/StepProgress';
import { CaseBanners } from '../components/case/CaseBanners';
import { ChatTimeline } from '../components/case/Chat';
import { CloseCard } from '../components/case/LaterForms';
import { SidePanel } from '../components/case/SidePanel';
import { TransitionFooter } from '../components/case/Transition';
import { useCase, useEvaluation, useStep } from '../components/case/hooks';
import { ErrorBanner, Skeleton } from '../components/ui';
import { DialogueView } from '../components/dialogue/DialogueView';
import { DialogueComposer } from '../components/dialogue/DialogueComposer';
import { useDialogue } from '../components/dialogue/useDialogue';
import { lastQuestion, placeholderFor, questionsFinished } from '../components/dialogue/messages';
import { STEP_TITLES, type AdviceItem, type Case, type Evaluation, type StepInfo } from '../lib/types';
import { LegalOfficer } from '../components/illustrations';

/** 1~10단계 대화 화면(재설계, 1~4·5~10단계 대본). 우측은 문서 초안 | 할 일 | 근거. */
function DialogueWorkspace({ cs, viewing, info, ev, stepLoading }: { cs: Case; viewing: number; info: StepInfo | undefined; ev: Evaluation | undefined; stepLoading: boolean }) {
  const d = useDialogue(cs, viewing);
  useHangulSync(cs, viewing);  // 한글에서 저장하면 반영(2026-12-12)
  const [tab, setTab] = useState<'docs' | 'check' | 'src'>('docs');
  const advance = useRef<(() => void) | null>(null);
  const registerAdvance = useCallback((fn: (() => void) | null) => { advance.current = fn; }, []);
  const q = lastQuestion(d.messages);
  // 근거 탭: 지금까지 대화에 나온 유의사항(조문 원문 포함)
  const shown: AdviceItem[] = d.messages.filter((m) => m.type === 'advice')
    .map((m) => ({ id: m.id, title: m.payload.title, text: m.payload.text, level: m.payload.level, sources: m.payload.sources ?? [], source_ids: [], guide_item: null }));
  return (
    <div className="bd">
      <section className="ch" aria-label="대화">
        <div className="ch-head">
          <span className="ch-av"><LegalOfficer size={40} /><i className="on" aria-hidden="true" /></span>
          <div className="ch-who"><b>징계업무 도우미</b><span>{viewing}단계 {STEP_TITLES[viewing - 1]} · 말씀하시면 오른쪽 서식에 바로 채워요</span></div>
        </div>
        {d.loading ? <Skeleton lines={5} /> : (
          <ChatTimeline messages={d.messages} follow={d.pendingText}>
            <CaseBanners c={cs} viewing={viewing} />
            <DialogueView c={cs} messages={d.messages} onUndo={d.undo} undoError={d.undoError} undoing={d.undoing}
              onAdvance={() => advance.current?.()} hlFailed={d.hlFailed} onRetry={d.retryJob} pendingText={d.pendingText} onQuick={(t) => { d.send(t).catch(() => undefined); }} sending={d.sending} />
            {d.listError ? <ErrorBanner error={d.listError} /> : null}
            {/* 10단계 마무리 뒤 종결(보관)은 말이 아니라 버튼으로(되돌리기 어려운 동작) */}
            {viewing === 10 && cs.lifecycle === 'active' && d.messages.some((m) => m.type === 'step_done') && <div className="inline-form"><CloseCard c={cs} /></div>}
          </ChatTimeline>
        )}
        <PolishProgress active={d.polishing} count={d.polishCount} result={d.polishResult} />
        <PolishProgress mode="group" active={d.grouping} count={d.groupCount} result={d.groupResult} />
        <DialogueComposer disabled={cs.lifecycle !== 'active' || d.polishing || d.grouping || d.recommending} placeholder={placeholderFor(q, questionsFinished(d.messages))} onSend={d.send}
          sending={d.sending} error={d.sendError} focusKey={q?.slot} onStop={d.stop} stopState={d.stopState} stopped={d.stopped} />
      </section>
      <SidePanel c={cs} briefing={info?.briefing} precedents={info?.precedents} advice={shown} docs={info?.documents} redeliver={info?.delivered_changed} docsLoading={stepLoading} ev={ev} tab={tab} setTab={setTab}
        footer={<TransitionFooter c={cs} viewing={viewing} ev={ev} onShowChecks={() => setTab('check')} registerAdvance={registerAdvance} />} />
    </div>
  );
}

/** /cases/:caseId/steps/:step — 상단 10단계 + 중앙 챗봇 + 우측 문서·점검·근거 (시안 Main, PRD §3.2). */
export function CaseWorkspace() {
  const { caseId = '', step: stepParam = '1' } = useParams();
  const viewing = Math.min(10, Math.max(1, Number(stepParam) || 1));
  const setLastCase = useUi((s) => s.setLastCase);
  const c = useCase(caseId);
  const rev = c.data?.revision;
  const step = useStep(caseId, viewing, rev);
  const ev = useEvaluation(caseId, viewing, rev);
  useEffect(() => { setLastCase(caseId, viewing); }, [caseId, viewing, setLastCase]);  // 마지막으로 본 단계를 기억(2026-12-12)

  if (c.isLoading) return <main className="mn"><Skeleton lines={8} /></main>;
  if (c.isError) return <main className="mn"><ErrorBanner error={c.error} onRetry={() => c.refetch()} /></main>;
  const cs = c.data!;
  if (viewing > cs.current_step) return <Navigate to={`/cases/${cs.id}/steps/${cs.current_step}`} replace />;

  return (
    <main className="mn ws">
      <CaseHeader c={cs} draftSavedAt={null} draftState="idle" warnCount={ev.data?.needs_confirmation ?? 0} />
      <StepProgress c={cs} viewing={viewing} />
      <DialogueWorkspace cs={cs} viewing={viewing} info={step.data} ev={ev.data} stepLoading={step.isLoading} />
    </main>
  );
}
