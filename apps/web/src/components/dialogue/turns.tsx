import type { ReactNode } from 'react';
import type { Case, Message } from '../../lib/types';
import { AnswerCard } from '../case/Chat';
import { PrecedentList } from '../case/Precedents';
import { Check, Warn } from '../icons';
import { ClipboardGavel, LegalOfficer, SparkIcon, TaskIcons } from '../illustrations';
import { ArticleRefs, FoldedRefs } from '../knowledge/ArticleRefs';
import { LawChanged } from '../LawNotice';
import { Chip, ErrorBanner } from '../ui';
import { AdviceSay, BotSay } from './Bubbles';
import { CitedAnswer } from './CitedAnswer';
import { canUndo, questionLead } from './messages';
import { AppliedPills } from './pills';
import { RecommendWait } from './RecommendWait';

type Failed = (key: string) => boolean;
type Retry = ((key: string) => void) | undefined;

/** 단계 시작 안내: 캐릭터 인사와 이 단계에서 할 일. */
export function IntroTurn({ m }: { m: Message }) {
  const p = m.payload ?? {};
  return (
    <BotSay wide tone="intro" cont>
      <div className="intro-hero">
        <LegalOfficer size={56} />
        <p className="intro-text">{p.text}</p>
        <span className="intro-art"><ClipboardGavel width={96} /></span>
      </div>
      {p.tasks?.length > 0 && (
        <div className="task-cards" aria-label="이 단계에서 할 일">
          <b className="task-head">{p.tasks_head}</b>
          <ul>{p.tasks.map((t: string, k: number) => { const I = TaskIcons[k % TaskIcons.length]; return <li key={t}><span className="task-ic"><I /></span><span>{t}</span></li>; })}</ul>
        </div>
      )}
      {p.note && <p className="intro-note"><SparkIcon />{p.note}</p>}
    </BotSay>
  );
}

/** 질문에 바로 누를 수 있는 답(질문 문구가 안내한 것만): '모르면 모름', '없으면 없어요'. */
function quickReplies(text: string): string[] {
  const out: string[] = [];
  if (/모르면|모름/.test(text)) out.push('모름');
  if (/없으면|없어요|해당 없/.test(text)) out.push('없어요');
  if (/나중에/.test(text)) out.push('나중에 알려 드릴게요');
  return out;
}

/** 질문. onQuick이 있으면(지금 답할 질문) 빠른 답 단추를 보인다. */
export function QuestionTurn({ m, cont, num, onQuick, sending }: { m: Message; cont: boolean; num: number; onQuick?: (text: string) => void; sending?: boolean }) {
  const p = m.payload ?? {};
  const qr = onQuick ? quickReplies(p.text ?? '') : [];
  return (
    <BotSay cont={cont} tone="ask" num={num}>
      <p style={{ margin: 0, whiteSpace: 'pre-wrap' }} data-slot={p.slot}>{questionLead(p)}</p>
      {/* AI가 고른 후보가 들어 있으면 질문에 한 번만 밝힌다(2026-12-25, 가이드라인 UJ 4-3-a: AI 생성 결과 표시).
          후보마다 붙이던 표시는 12-12·12-14에 지웠고, 그 대신 목록 전체에 하나만 둔다. */}
      {[...(p.duty_options ?? []), ...(p.recommendations ?? [])].some((r: any) => r.ai) && (
        <p className="nt ai-rec-note" style={{ margin: '4px 0 0' }}><Chip tone="w">AI 추천 포함</Chip> AI가 고른 후보가 들어 있어요. 맞는지 확인하고 골라 주세요.</p>
      )}
      {p.recommendations?.length > 0 && (
        <ol style={{ margin: '4px 0 0', paddingLeft: 20, fontSize: 14 }}>
          {p.recommendations.map((r: any) => <li key={r.category}><b>{r.category}</b>{!r.ai && <> — {r.reason}</>} <span className="nt">({r.basis})</span>{r.ref && <span className="nt"> {r.ref}</span>}</li>)}
        </ol>
      )}
      <LawChanged names={p.law_changed} />
      {p.warning && <p className="w-t" style={{ margin: '4px 0 0', fontSize: 13 }}><Warn /> {p.warning}</p>}
      {p.refs?.length > 0 && (p.slot === 'duty'
        ? <FoldedRefs label="의무 조항 목록" refs={p.refs} />  /* 2026-12-12 사용자 요청: 접어 두고 눌러서 펼침 */
        : <ArticleRefs refs={p.refs} />)}
      {p.why && <details style={{ marginTop: 4 }}><summary className="nt">왜 묻나요?</summary><p className="nt" style={{ margin: '2px 0 0' }}>{p.why}</p></details>}
      {qr.length > 0 && (
        <div className="quick" role="group" aria-label="빠른 답">
          {qr.map((t) => <button key={t} type="button" className="quick-btn" disabled={sending} onClick={() => onQuick!(t)}>{t}</button>)}
        </div>
      )}
    </BotSay>
  );
}

const HIDE = /\/(title|linked_act_ids|date_mode)$/;

/** 반영 알림: 넣은 값과 되돌리기. */
export function AppliedTurn({ m, cont, undoable, undoing, undoError, onUndo }: {
  m: Message; cont: boolean; undoable: boolean; undoing: boolean; undoError: unknown; onUndo: (messageId: string) => void;
}) {
  const p = m.payload ?? {};
  const pills = ((p.changes ?? []) as any[]).filter((x) => !HIDE.test(x.path) && x.new !== null && x.new !== '');
  return (
    <BotSay cont={cont} tone="ok">
      <div className="ok-head"><span className="ok-badge"><Check />반영</span>
        {canUndo(m) && undoable && <button className="btn plain sm link-btn" disabled={undoing} onClick={() => onUndo(p.undo_message_id)}>되돌리기</button>}</div>
      {pills.length > 0 && <AppliedPills pills={pills} />}
      <p className="ok-text">{p.text}</p>
      <LawChanged names={p.law_changed} />
      {p.refs?.length > 0 && <ArticleRefs refs={p.refs} />}
      {p.preview && <p className="nt draft-note">{p.preview_head}</p>}
      {undoError ? <ErrorBanner error={undoError} /> : null}
    </BotSay>
  );
}

/** 유의사항. */
export function AdviceTurn({ m, cont }: { m: Message; cont: boolean }) {
  const p = m.payload ?? {};
  return <><AdviceSay cont={cont} a={{ id: m.id, title: p.title, text: p.text, level: p.level, sources: [...(p.sources ?? []), ...(p.refs ?? [])], source_ids: [], guide_item: null }} /><LawChanged names={p.law_changed} /></>;
}

/** 규정 질문의 답: 단계 할 일, 근거 인용, 또는 근거 없음. */
export function AnswerTurn({ c, m, cont, messages, failed }: { c: Case; m: Message; cont: boolean; messages: Message[]; failed: Failed }) {
  const p = m.payload ?? {};
  return (
    <BotSay wide cont={cont}>
      {p.follow_up_of && <p className="nt follow-of" style={{ margin: '0 0 4px' }}>앞 질문 ‘{p.follow_up_of}’에 이어서 찾았어요.</p>}
      {p.search_keywords && p.search_question && <p className="nt follow-of" style={{ margin: '0 0 4px' }}>핵심어 ‘{p.search_question}’(으)로 찾았어요.</p>}
      {p.status === 'guided' ? (
        <>
          <p style={{ margin: 0 }}>{p.text}</p>
          <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{(p.tasks ?? []).map((t: any) => <li key={t.id}>{t.text}</li>)}</ul>
        </>
      ) : p.status === 'cited' ? <CitedAnswer c={c} m={m} messages={messages} failed={failed(m.id)} exFailed={failed(`ex:${m.id}`)} /> : <AnswerCard m={m} />}
      {p.status === 'cited' && p.precedents && <PrecedentList label={p.precedents.label}
        notice="질문과 쟁점이 겹치는 판례예요. 요지는 사용자 정리이며 판결 원문 전체가 아니고, AI 설명에는 쓰지 않아요." items={p.precedents.items} />}
      {(p.term_hints ?? []).map((h: any) => (
        <p key={h.term} className="nt" style={{ margin: '4px 0 0' }}>‘{h.term}’은 지금은 쓰지 않는 용어예요. 현행 용어는 ‘{h.current}’이에요. {h.note}
          {' '}<Chip tone="w">구법</Chip>{/* 구법 용어 안내 표시(2026-12-15 사용자 요청: '법무 검토 전' 대신 '구법') */}</p>
      ))}
    </BotSay>
  );
}

/** 정리한 사실 표. */
export function FactsTurn({ m }: { m: Message }) {
  const p = m.payload ?? {};
  return (
    <BotSay wide>
      <p style={{ margin: 0 }}>{p.text}</p>
      {(p.sections ?? []).map((sec: any) => (
        <div key={sec.title} className="check-box" style={{ marginTop: 6 }}>
          <b style={{ fontSize: 14 }}>{sec.title}</b>
          <table className="tbl" style={{ marginTop: 4 }}><tbody>
            {sec.items.map((it: any) => <tr key={it.label}><td style={{ width: 130 }}>{it.label}</td><td style={{ whiteSpace: 'pre-wrap' }}>{it.value}</td></tr>)}
          </tbody></table>
        </div>
      ))}
    </BotSay>
  );
}

/** 글 안의 핵심 문장들을 형광 표시로 감싼다(찾지 못한 문장은 무시, 겹치면 앞의 것). */
function markParts(text: string, marks: unknown): ReactNode[] {
  const list = (Array.isArray(marks) ? marks : marks ? [marks] : []).filter((m): m is string => typeof m === 'string' && m.length > 0 && text.includes(m));
  const out: ReactNode[] = [];
  let rest = text;
  let k = 0;
  while (rest) {
    let best = -1;
    let hit = '';
    for (const m of list) {
      const i = rest.indexOf(m);
      if (i >= 0 && (best < 0 || i < best)) { best = i; hit = m; }
    }
    if (best < 0) { out.push(rest); break; }
    if (best > 0) out.push(rest.slice(0, best));
    out.push(<mark key={k++} className="warn-mark">{hit}</mark>);
    rest = rest.slice(best + hit.length);
  }
  return out;
}

/** 2단계 추천 기다림(시안 5판). */
function RecommendTurn({ m, failed, onRetry }: { m: Message; failed: Failed; onRetry: Retry }) {
  const p = m.payload ?? {};
  return <RecommendWait title={String(p.text)} actLabel={p.act_label} slot={p.slot === 'charge' ? 'charge' : 'duty'}
                expect={Number(p.expect_seconds) || 0} failed={failed(`recommend:${m.id}`)} onRetry={onRetry ? () => onRetry(`recommend:${m.id}`) : undefined} />;
}

/** 안내·경고. waiting: 추천 질문이 아직 오지 않았다(오면 이 자리는 사라지고 질문 말풍선이 대신한다). */
export function NoticeTurn({ m, failed, onRetry, waiting }: { m: Message; failed: Failed; onRetry: Retry; waiting: boolean }) {
  const p = m.payload ?? {};
  if (p.recommend === 'pending') return waiting ? <RecommendTurn m={m} failed={failed} onRetry={onRetry} /> : null;
  const job = p.polish === 'pending' ? `polish:${m.id}` : p.group === 'pending' ? `group:${m.id}` : null;
  const stuck = job && failed(job) ? job : null;
  return (
    <div>
      {p.level === 'warning' && p.procedural ? (
        // 절차상 문제가 있을 수 있다는 안내(2026-12-05 사용자 요청): 일반 안내와 구분되는 주황·빨강 경고 상자 + 핵심 형광 표시
        <div className="proc-warn" role="alert">
          <div className="proc-warn-h"><Warn /> 절차 확인 필요</div>
          <p>{markParts(String(p.text), p.highlight)}</p>
        </div>
      ) : (
        <p className={'nt ' + (p.level === 'warning' ? 'w-t' : '')} style={{ display: 'flex', gap: 4, alignItems: 'center', fontSize: 13, margin: 0 }}><Warn />{p.text}</p>
      )}
      <LawChanged names={p.law_changed} />
      {stuck && (
          <p className="nt e-t" role="alert" style={{ margin: '4px 0 0 20px' }}>
            AI 정리를 마치지 못했어요.{' '}
            {onRetry && <button type="button" className="btn sm" onClick={() => onRetry(stuck)}>다시 시도</button>}
          </p>
      )}
      {(p.sources?.length > 0 || p.refs?.length > 0) && <div style={{ marginLeft: 20 }}><ArticleRefs refs={[...(p.sources ?? []), ...(p.refs ?? [])]} /></div>}
    </div>
  );
}

/** 단계 마무리. */
export function DoneTurn({ m, onAdvance }: { m: Message; onAdvance?: () => void }) {
  const p = m.payload ?? {};
  return (
    <BotSay wide>
      <p style={{ margin: 0 }}><b>{p.text}</b> {p.summary}</p>
      {p.sources?.length > 0 && <div style={{ marginTop: 4 }}><ArticleRefs refs={p.sources} /></div>}
      {p.todo?.length > 0 && (
        <div className="check-box"><b style={{ fontSize: 14 }}>직접 하실 일</b>
          <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{p.todo.map((t: string) => <li key={t}>{t}</li>)}</ul></div>
      )}
      {p.missing?.length > 0 && (
        <div className="check-box"><b style={{ fontSize: 14 }}>아직 빈 내용</b>
          <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{p.missing.map((t: string) => <li key={t}>{t}</li>)}</ul></div>
      )}
      {onAdvance && <div style={{ marginTop: 6 }}><button className="btn pri sm" onClick={onAdvance}>다음 단계로</button></div>}
    </BotSay>
  );
}
