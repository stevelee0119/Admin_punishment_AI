import type { Case, Message } from '../../lib/types';
import { Check, Warn } from '../icons';
import { Chip, ErrorBanner } from '../ui';
import { AnswerCard } from '../case/Chat';
import { AdviceSay, BotSay, UserSay } from '../case/GuidedConversation';
import { canUndo, kindOf } from './messages';

/** 1~4단계 대화 말풍선(대본 §1): 시작 안내 → 질문 → 답 → 반영했어요[되돌리기] → 유의사항 → … → 단계 마무리[다음 단계로]. */
export function DialogueView({ c, messages, onUndo, undoError, undoing, onAdvance }: {
  c: Case; messages: Message[]; onUndo: (messageId: string) => void; undoError: Record<string, unknown>; undoing: boolean; onAdvance?: () => void;
}) {
  const closed = c.lifecycle !== 'active';
  return (
    <>
      {messages.map((m) => {
        const p = m.payload ?? {};
        switch (kindOf(m)) {
          case 'user':
            return <UserSay key={m.id}><span style={{ whiteSpace: 'pre-wrap' }}>{p.text}</span></UserSay>;
          case 'intro':
            return (
              <BotSay key={m.id} wide>
                <p style={{ margin: 0 }}>{p.text}</p>
                {p.tasks?.length > 0 && (
                  <div className="check-box" aria-label="이 단계에서 할 일">
                    <b style={{ fontSize: 14 }}>{p.tasks_head}</b>
                    <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{p.tasks.map((t: string) => <li key={t}>{t}</li>)}</ul>
                  </div>
                )}
                {p.note && <p className="nt" style={{ marginTop: 4 }}>{p.note}</p>}
              </BotSay>
            );
          case 'question':
            return (
              <BotSay key={m.id}>
                <p style={{ margin: 0, whiteSpace: 'pre-wrap' }} data-slot={p.slot}>{p.recommendations ? p.text.split(' 1. ')[0] : p.text}</p>
                {p.recommendations?.length > 0 && (
                  <ol style={{ margin: '4px 0 0', paddingLeft: 20, fontSize: 14 }}>
                    {p.recommendations.map((r: any) => <li key={r.category}><b>{r.category}</b> — {r.reason} <span className="nt">({r.basis})</span></li>)}
                  </ol>
                )}
                {p.warning && <p className="w-t" style={{ margin: '4px 0 0', fontSize: 13 }}><Warn /> {p.warning}</p>}
                {p.why && <details style={{ marginTop: 4 }}><summary className="nt">왜 묻나요?</summary><p className="nt" style={{ margin: '2px 0 0' }}>{p.why}</p></details>}
              </BotSay>
            );
          case 'applied':
            return (
              <BotSay key={m.id}>
                <div className="row" style={{ minHeight: 0, gap: 8, alignItems: 'center' }}>
                  <span className="ok-t" style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}><Check />{p.text}</span>
                  {canUndo(m) && !closed && <button className="btn plain sm link-btn" disabled={undoing} onClick={() => onUndo(p.undo_message_id)}>되돌리기</button>}
                </div>
                {undoError[p.undo_message_id] ? <ErrorBanner error={undoError[p.undo_message_id]} /> : null}
              </BotSay>
            );
          case 'advice':
            return <AdviceSay key={m.id} a={{ id: m.id, title: p.title, text: p.text, level: p.level, sources: p.sources ?? [], source_ids: [], guide_item: null }} />;
          case 'answer':
            return (
              <BotSay key={m.id} wide>
                {p.status === 'guided' ? (
                  <>
                    <p style={{ margin: 0 }}>{p.text}</p>
                    <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{(p.tasks ?? []).map((t: any) => <li key={t.id}>{t.text}</li>)}</ul>
                  </>
                ) : <AnswerCard m={m} />}
                {(p.term_hints ?? []).map((h: any) => (
                  <p key={h.term} className="nt" style={{ margin: '4px 0 0' }}>‘{h.term}’은 지금은 쓰지 않는 용어예요. 현행 용어는 ‘{h.current}’이에요. {h.note}
                    {h.review_state !== 'reviewed' && <> <Chip tone="w">법무 검토 전</Chip></>}</p>
                ))}
              </BotSay>
            );
          case 'notice':
            return <p key={m.id} className={'nt ' + (p.level === 'warning' ? 'w-t' : '')} style={{ display: 'flex', gap: 4, alignItems: 'center', fontSize: 13 }}><Warn />{p.text}</p>;
          case 'done':
            return (
              <BotSay key={m.id} wide>
                <p style={{ margin: 0 }}><b>{p.text}</b> {p.summary}</p>
                {p.todo?.length > 0 && (
                  <div className="check-box"><b style={{ fontSize: 14 }}>직접 하실 일</b>
                    <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{p.todo.map((t: string) => <li key={t}>{t}</li>)}</ul></div>
                )}
                {p.missing?.length > 0 && (
                  <div className="check-box"><b style={{ fontSize: 14 }}>아직 빈 내용</b>
                    <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{p.missing.map((t: string) => <li key={t}>{t}</li>)}</ul></div>
                )}
                {onAdvance && !closed && c.current_step === m.step && <div style={{ marginTop: 6 }}><button className="btn pri sm" onClick={onAdvance}>다음 단계로</button></div>}
              </BotSay>
            );
          default:
            return null;
        }
      })}
    </>
  );
}
