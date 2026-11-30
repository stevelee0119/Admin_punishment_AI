import { useCallback, useEffect, useRef, useState } from 'react';
import { Navigate, useParams } from 'react-router-dom';
import { useUi } from '../lib/store';
import { CaseHeader } from '../components/case/CaseHeader';
import { StepProgress } from '../components/case/StepProgress';
import { CaseBanners } from '../components/case/CaseBanners';
import { GuidedConversation } from '../components/case/GuidedConversation';
import { ChatComposer, ChatTimeline } from '../components/case/Chat';
import { SidePanel } from '../components/case/SidePanel';
import { TransitionFooter } from '../components/case/Transition';
import { useCase, useEvaluation, useMessages, useStep } from '../components/case/hooks';
import { ErrorBanner, Skeleton } from '../components/ui';
import { DialogueView } from '../components/dialogue/DialogueView';
import { DialogueComposer } from '../components/dialogue/DialogueComposer';
import { useDialogue } from '../components/dialogue/useDialogue';
import { lastQuestion, placeholderFor } from '../components/dialogue/messages';
import type { AdviceItem, Case, Evaluation, StepInfo } from '../lib/types';

/** 1~4단계: 대화 엔진 화면(재설계, 대본 §1). 우측은 문서 초안 | 할 일 | 근거. */
function DialogueWorkspace({ cs, viewing, info, ev, stepLoading }: { cs: Case; viewing: number; info: StepInfo | undefined; ev: Evaluation | undefined; stepLoading: boolean }) {
  const d = useDialogue(cs, viewing);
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
        {d.loading ? <Skeleton lines={5} /> : (
          <ChatTimeline messages={d.messages}>
            <CaseBanners c={cs} viewing={viewing} />
            <DialogueView c={cs} messages={d.messages} onUndo={d.undo} undoError={d.undoError} undoing={d.undoing}
              onAdvance={() => advance.current?.()} hlFailed={d.hlFailed} />
            {d.listError ? <ErrorBanner error={d.listError} /> : null}
          </ChatTimeline>
        )}
        <DialogueComposer disabled={cs.lifecycle !== 'active'} placeholder={placeholderFor(q)} onSend={d.send}
          sending={d.sending} error={d.sendError} focusKey={q?.slot} />
      </section>
      <SidePanel c={cs} mode="dialogue" briefing={info?.briefing} advice={shown} docs={info?.documents} docsLoading={stepLoading} ev={ev} tab={tab} setTab={setTab}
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
  const msgs = useMessages(caseId, viewing);
  const [focus, setFocus] = useState<string | null>(null);  // ‘수정’ 중인 질문: 채팅 답변을 그 질문에 연결
  const [tab, setTab] = useState<'docs' | 'check' | 'src'>('docs');
  const [draft, setDraft] = useState<{ state: 'idle' | 'saving' | 'saved' | 'error'; at: string | null }>({ state: 'idle', at: null });
  useEffect(() => { setLastCase(caseId); }, [caseId, setLastCase]);

  if (c.isLoading) return <main className="mn"><Skeleton lines={8} /></main>;
  if (c.isError) return <main className="mn"><ErrorBanner error={c.error} onRetry={() => c.refetch()} /></main>;
  const cs = c.data!;
  if (viewing > cs.current_step) return <Navigate to={`/cases/${cs.id}/steps/${cs.current_step}`} replace />;
  const info = step.data;
  const drafts = info?.drafts ?? {};
  const onDraft = (s: 'saving' | 'saved' | 'error', at?: string) => setDraft((d) => ({ state: s, at: at ?? d.at }));

  return (
    <main className="mn ws">
      <CaseHeader c={cs} draftSavedAt={draft.at} draftState={draft.state} warnCount={ev.data?.needs_confirmation ?? 0} />
      <StepProgress c={cs} viewing={viewing} />
      {viewing <= 4 ? <DialogueWorkspace cs={cs} viewing={viewing} info={info} ev={ev.data} stepLoading={step.isLoading} /> : (
      <div className="bd">
        <section className="ch" aria-label="대화">
          {!info ? <Skeleton lines={5} /> : (
            <ChatTimeline messages={msgs.data ?? []}>
              <CaseBanners c={cs} viewing={viewing} />
              <GuidedConversation c={cs} info={info} messages={msgs.data ?? []} ev={ev.data} drafts={drafts} onDraft={onDraft} onFocus={setFocus} />
              {msgs.isError ? <ErrorBanner error={msgs.error} onRetry={() => msgs.refetch()} /> : null}
            </ChatTimeline>
          )}
          <ChatComposer c={cs} step={viewing} disabled={cs.lifecycle !== 'active'} guideItem={(focus && info?.guide?.items.find((i) => i.id === focus)) || info?.guide?.items.find((i) => i.status === 'current')} />
        </section>
        <SidePanel c={cs} advice={info?.advice} docs={info?.documents} docsLoading={step.isLoading} ev={ev.data} tab={tab} setTab={setTab}
          footer={<TransitionFooter c={cs} viewing={viewing} ev={ev.data} onShowChecks={() => setTab('check')} />} />
      </div>
      )}
    </main>
  );
}
