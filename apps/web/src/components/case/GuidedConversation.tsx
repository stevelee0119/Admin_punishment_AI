import { AllegationWidget } from './AllegationForms';
import { useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import type { AdviceItem, Case, Evaluation, GuideItem, Message, StepInfo } from '../../lib/types';
import { Chip, ErrorBanner, StatusLabel } from '../ui';
import { Warn } from '../icons';
import { Bubble } from './Chat';
import { ActsForm, NoticeWidget, SubjectForm, type DraftStatus } from './S01Forms';
import { NarrativeWidget, PartiesWidget } from './S02Forms';
import { AwardStatus, FinalNotes, MaterialsWidget, PrefsWidget, QuestionsWidget } from './S03Forms';
import { ChangeWidget, DecisionWidget, ScheduleWidget, TextCard } from './S04Forms';
import { CloseCard, FieldsWidget, MembersWidget, VoteWidget } from './LaterForms';

/** 챗봇 아바타(자체 제작 중립 아이콘, PRD §3.2: 장식은 선택이며 외부 자산을 쓰지 않음). */
export function BotAvatar() {
  return (
    <span className="avatar bot-av" aria-hidden="true">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
        <rect x="4" y="7" width="16" height="12" rx="5" /><path d="M12 3v4M9 12.5h.01M15 12.5h.01M9.5 16h5" />
      </svg>
    </span>
  );
}

export function UserAvatar() {
  return (
    <span className="avatar user-av" aria-hidden="true">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><circle cx="12" cy="8" r="4" /><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7z" /></svg>
    </span>
  );
}

export function BotSay({ children, num, wide }: { children: ReactNode; num?: number; wide?: boolean }) {
  return (
    <div className="bot-row">
      {num ? <span className="qnum" aria-label={`질문 ${num}`}>{num}</span> : <BotAvatar />}
      <div className={'bot-bubble' + (wide ? ' wide' : '')}>{children}</div>
    </div>
  );
}

export function UserSay({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="user-row">
      <div className="me">{children}{action && <div style={{ marginTop: 4, textAlign: 'right' }}>{action}</div>}</div>
      <UserAvatar />
    </div>
  );
}

/** 절차별 유의사항을 챗봇이 조언한다. 근거 조문을 함께 밝히며, 법무 검토 전 원문임을 표시한다. */
export function AdviceSay({ a }: { a: AdviceItem }) {
  return (
    <BotSay>
      <div className="row" style={{ minHeight: 0, gap: 6 }}>
        <span className={a.level === 'caution' ? 'w-t' : 'nt'} style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}><Warn />유의사항</span>
        <b style={{ fontSize: 14 }}>{a.title}</b>
      </div>
      <p style={{ margin: '2px 0 0', fontSize: 14 }}>{a.text}</p>
      {a.sources.length > 0 && (
        <p className="nt" style={{ marginTop: 2 }}>
          근거: {a.sources.map((s) => `${s.document_name} ${s.article_locator}`).join(', ')} <Chip tone="w">법무 검토 전 원문</Chip>
        </p>
      )}
    </BotSay>
  );
}

function Widget({ item, c, drafts, onDraft, onChanged }: { item: GuideItem; c: Case; drafts: Record<string, any>; onDraft: DraftStatus; onChanged: () => void }) {
  switch (item.widget) {
    case 'subject': return <SubjectForm key={'subj:' + (c.subject.name?.revision ?? 0)} c={c} drafts={drafts} onDraft={onDraft} alwaysOpen />;
    case 'acts': return <ActsForm c={c} drafts={drafts} onDraft={onDraft} title="행위 입력 카드" />;
    case 'notice': return <NoticeWidget c={c} />;
    case 'narrative': return <NarrativeWidget c={c} />;
    case 'parties': return <PartiesWidget c={c} />;
    case 'questions': return <QuestionsWidget c={c} />;
    case 'prefs': return <PrefsWidget c={c} />;
    case 'materials': return <MaterialsWidget c={c} />;
    case 'awards': return <AwardStatus c={c} />;
    case 'notes': return <FinalNotes c={c} />;
    case 'change': return (
      <>
        <ChangeWidget c={c} onChanged={onChanged} />
        {c.case_fields.allegation_change?.value === 'changed' && <ActsForm c={c} drafts={drafts} onDraft={onDraft} title="행위 추가·제외·건명 또는 내용 수정" />}
      </>
    );
    case 'opinion': return <div className="card"><TextCard c={c} field="investigation_opinion" label="조사 의견" help="조사결과보고 초안에 들어갑니다." /></div>;
    case 'schedule': return <ScheduleWidget c={c} />;
    case 'allegation': return <AllegationWidget c={c} />;
    case 'decision': return <DecisionWidget c={c} />;
    case 'fields': return <FieldsWidget key={item.id + ':' + c.revision} c={c} item={item} />;
    case 'table': return <MembersWidget c={c} />;
    case 'vote': return <VoteWidget c={c} />;
    default: return null;
  }
}

/**
 * 중앙 챗봇 대화 (PRD §3.3~3.5, §4.1).
 * 단계 안내 → 한 번에 하나의 주 질문(①②③) → 사용자 답변 → (확인 카드) → 점검 요약.
 * 입력 카드는 '지금 질문'의 말풍선 아래에만 펼친다. 답한 질문은 사용자 답변으로 접고 ‘수정’으로 다시 연다.
 * 자유 입력 메시지와 AI 확인 카드는 답하던 질문 아래에 이어서 보인다.
 */
export function GuidedConversation({ c, info, messages, ev, drafts, onDraft }: {
  c: Case; info: StepInfo; messages: Message[]; ev: Evaluation | undefined; drafts: Record<string, any>; onDraft: DraftStatus;
}) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState<string | null>(null);
  const [skipErr, setSkipErr] = useState<unknown>(null);
  const g = info.guide;
  const closed = c.lifecycle !== 'active';
  const byItem = new Map<string, Message[]>();
  const loose: Message[] = [];
  for (const m of messages) {
    const k = m.payload?.guide_item as string | undefined;
    if (k && g?.items.some((i) => i.id === k)) byItem.set(k, [...(byItem.get(k) ?? []), m]);
    else loose.push(m);
  }
  const gc = (drafts.guide?.content ?? {}) as { skipped?: string[]; confirmed?: string[] };
  const skipped: string[] = gc.skipped ?? [];
  const confirmed: string[] = gc.confirmed ?? [];
  const toggle = (list: string[], id: string, on: boolean) => (on ? Array.from(new Set([...list, id])) : list.filter((x) => x !== id));
  async function saveGuide(content: { skipped: string[]; confirmed: string[] }) {
    setSkipErr(null);
    try {
      await invoke('drafts.put', { params: { caseId: c.id, widget: 'guide' }, body: { step: info.step, content } });
      await qc.invalidateQueries({ queryKey: ['step', c.id] });
    } catch (e) { setSkipErr(e); }
  }
  const setSkip = (id: string, skip: boolean) => saveGuide({ skipped: toggle(skipped, id, skip), confirmed });
  /** 여러 개를 입력하는 질문은 사용자가 ‘모두 입력했어요’라고 확인해야 다음 질문으로 넘어간다. */
  const setConfirmed = (id: string, on: boolean) => saveGuide({ skipped, confirmed: toggle(confirmed, id, on) });

  if (!g) {
    return (
      <>
        <BotSay><b>{info.code} {info.title}</b>{info.questions.map((q) => <p key={q} style={{ margin: '6px 0 0' }}>{q}</p>)}
          <p className="nt" style={{ marginTop: 6 }}>이 단계의 입력 카드와 문서는 {info.milestone} 마일스톤에서 구현합니다. 지금은 질문 입력과 단계 이동만 할 수 있습니다.</p>
        </BotSay>
        {messages.map((m) => <Bubble key={m.id} c={c} m={m} />)}
      </>
    );
  }

  const visible = g.items.filter((i) => i.status !== 'pending' && i.status !== 'not_applicable');
  const checks = (ev?.results ?? []).filter((r) => r.status !== 'not_applicable');
  return (
    <>
      <BotSay>
        <p style={{ margin: 0 }}>안녕하세요. 징계업무 보조 AI입니다.</p>
        <p style={{ margin: '2px 0 0' }}>{g.intro}</p>
        <p className="nt" style={{ marginTop: 4 }}>질문에 문장으로 답하거나, 질문 아래 입력 카드로 직접 입력할 수 있어요.</p>
      </BotSay>
      {visible.map((it) => {
        const open = !closed && (it.status === 'current' || editing === it.id);
        const msgs = byItem.get(it.id) ?? [];
        return (
          <div key={it.id} className="qa" data-guide={it.id} data-status={it.status}>
            <BotSay num={it.no}>
              <span>{it.text}</span>{it.optional && <span className="nt"> (선택)</span>}
              {it.hint && <div className="nt" style={{ marginTop: 2 }}>{it.hint}</div>}
            </BotSay>
            {(open || it.status === 'done') && info.advice.filter((a) => a.guide_item === it.id).map((a) => <AdviceSay key={a.id} a={a} />)}
            {msgs.map((m) => <Bubble key={m.id} c={c} m={m} />)}
            {it.status === 'done' && !open && (
              <UserSay action={!closed && <button className="btn plain sm link-btn" onClick={() => { if (it.multi) setConfirmed(it.id, false); setEditing(it.id); }}>수정</button>}>
                <span style={{ whiteSpace: 'pre-wrap' }}>{it.summary}</span>
              </UserSay>
            )}
            {it.status === 'skipped' && !open && (
              <UserSay action={!closed && <button className="btn plain sm link-btn" onClick={() => setSkip(it.id, false)}>답하기</button>}>
                <span className="nt">건너뜀</span>
              </UserSay>
            )}
            {open && (
              <div className="inline-form" aria-label={`질문 ${it.no} 입력 카드`}>
                <Widget item={it} c={c} drafts={drafts} onDraft={onDraft} onChanged={() => setEditing(it.id)} />
                <div className="row" style={{ minHeight: 0, gap: 8 }}>
                  {it.multi && it.ready && <button className="btn pri sm" onClick={() => { setEditing(null); setConfirmed(it.id, true); }}>모두 입력했어요</button>}
                  {editing === it.id && !it.multi && <button className="btn sm" onClick={() => setEditing(null)}>입력 카드 닫기</button>}
                  {it.optional && it.status === 'current' && <button className="btn sm" onClick={() => setSkip(it.id, true)}>건너뛰기</button>}
                  <span className="nt">또는 아래 입력창에 문장으로 적어도 됩니다.</span>
                </div>
              </div>
            )}
          </div>
        );
      })}
      {skipErr ? <ErrorBanner error={skipErr} /> : null}
      {g.complete && (
        <BotSay wide>
          <p style={{ margin: 0 }}>입력하신 내용을 바탕으로 이 단계의 확인 사항을 정리했어요.</p>
          {checks.length > 0 && (
            <div className="check-box">
              {checks.map((r) => (
                <div className="row" key={r.id} style={{ minHeight: 28 }}><StatusLabel status={r.status} width={96} /><span style={{ fontSize: 14 }}><b>{r.title}</b> — {r.message}</span></div>
              ))}
            </div>
          )}
          <p className="nt" style={{ marginTop: 4 }}>‘확인 필요’는 법무 검토를 마친 기준이 없어 프로그램이 판단하지 않은 항목입니다. 오른쪽에서 문서 초안을 만들고 다음 단계로 진행할 수 있어요.</p>
        </BotSay>
      )}
      {g.complete && info.step === 10 && c.lifecycle === 'active' && <div className="inline-form"><CloseCard c={c} /></div>}
      {loose.map((m) => <Bubble key={m.id} c={c} m={m} />)}
    </>
  );
}
