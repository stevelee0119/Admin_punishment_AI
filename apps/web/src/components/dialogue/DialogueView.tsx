import type { Case, Message } from '../../lib/types';
import { Check, Warn } from '../icons';
import { Chip, ErrorBanner } from '../ui';
import { AnswerCard } from '../case/Chat';
import { AdviceSay, BotSay, BotTyping, UserSay } from './Bubbles';
import { ClipboardGavel, RobotFace } from '../illustrations';
import { canUndo, highlightFor, kindOf, sentenceList } from './messages';

/** 1~4단계 대화 말풍선(대본 §1): 시작 안내 → 질문 → 답 → 반영했어요[되돌리기] → 유의사항 → … → 단계 마무리[다음 단계로]. */
/** 근거 인용 답변(계획 5): 찾은 조문 원문을 보여 주고, AI가 고른 '답하는 문장'을 원문 그대로 강조한다(바꿔 쓰지 않음). */
function CitedAnswer({ m, messages, failed }: { m: Message; messages: Message[]; failed: boolean }) {
  const p = m.payload;
  const hl = highlightFor(messages, m.id)?.payload;
  const picked = new Set<string>(hl?.state === 'ok' ? (hl.picks ?? []).map((x: any) => x.label) : []);
  const sents = sentenceList(p.sources ?? []);
  const pending = p.highlight === 'pending' && !hl && !failed;
  return (
    <div>
      <p style={{ margin: 0 }}>{p.text}</p>
      {pending && <p className="nt" role="status" style={{ margin: '4px 0 0' }}>답이 되는 문장을 찾는 중이에요… (AI, 잠시 걸릴 수 있어요)</p>}
      {hl?.state === 'ok' && <p className="nt" style={{ margin: '4px 0 0' }}>답이 되는 문장을 표시했어요. <Chip tone="w">{hl.notice}</Chip></p>}
      {hl?.state === 'not_found' && <p className="nt" style={{ margin: '4px 0 0' }}>찾은 규정에서 질문에 딱 맞는 문장을 고르지 못했어요. 원문을 확인해 주세요.</p>}
      {(p.sources ?? []).map((s: any, i: number) => {
        const mine = sents.filter((x) => x.source === i + 1);
        // 강조된 문장이 있는 근거만 펼친다(강조가 없으면 첫 근거). 나머지는 제목만 보이고 눌러서 연다.
        const open = picked.size ? mine.some((x) => picked.has(x.label)) : i === 0;
        return (
          <details key={s.id} open={open} style={{ marginTop: 6 }} data-source={`${s.doc_id}:${s.article_locator}`}>
            <summary className="nt" style={{ cursor: 'pointer' }}><b>{s.document_name} {s.article_locator}{s.title ? `(${s.title})` : ''}</b> <Chip tone="w">법무 검토 전 원문</Chip></summary>
            <div className="quote" style={{ fontSize: 13 }}>
              {mine.map((x) => (
                <span key={x.label}>{picked.has(x.label) ? <mark data-picked={x.label}>{x.text}</mark> : x.text} </span>
              ))}
            </div>
          </details>
        );
      })}
    </div>
  );
}

export function DialogueView({ c, messages, onUndo, undoError, undoing, onAdvance, hlFailed, pendingText }: {
  c: Case; messages: Message[]; onUndo: (messageId: string) => void; undoError: Record<string, unknown>; undoing: boolean; onAdvance?: () => void;
  hlFailed?: Set<string>; pendingText?: string | null;
}) {
  const closed = c.lifecycle !== 'active';
  const shown = messages.filter((m) => kindOf(m) !== 'highlight');
  return (
    <>
      {shown.map((m, i) => {
        const p = m.payload ?? {};
        const prev = shown[i - 1];
        const cont = !!prev && prev.role !== 'user' && kindOf(prev) !== 'notice' && kindOf(prev) !== 'user';
        switch (kindOf(m)) {
          case 'user':
            return <UserSay key={m.id}><span style={{ whiteSpace: 'pre-wrap' }}>{p.text}</span></UserSay>;
          case 'intro':
            return (
              <BotSay key={m.id} wide tone="intro">
                <div className="intro-hero">
                  <RobotFace />
                  <p className="intro-text">{p.text}</p>
                  <span className="intro-art"><ClipboardGavel /></span>
                </div>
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
              <BotSay key={m.id} cont={cont} tone="ask">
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
              <BotSay key={m.id} cont={cont} tone="ok">
                <p style={{ margin: 0 }}><span className="ok-mark" aria-hidden="true"><Check /></span>{p.text}
                  {canUndo(m) && !closed && <> <button className="btn plain sm link-btn" disabled={undoing} onClick={() => onUndo(p.undo_message_id)}>되돌리기</button></>}</p>
                {p.preview && (
                  <figure className="draft-preview" aria-label={p.preview_head}>
                    <figcaption>{p.preview_head}</figcaption>
                    <blockquote>{p.preview}</blockquote>
                  </figure>
                )}
                {undoError[p.undo_message_id] ? <ErrorBanner error={undoError[p.undo_message_id]} /> : null}
              </BotSay>
            );
          case 'advice':
            return <AdviceSay key={m.id} cont={cont} a={{ id: m.id, title: p.title, text: p.text, level: p.level, sources: p.sources ?? [], source_ids: [], guide_item: null }} />;
          case 'answer':
            return (
              <BotSay key={m.id} wide cont={cont}>
                {p.status === 'guided' ? (
                  <>
                    <p style={{ margin: 0 }}>{p.text}</p>
                    <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{(p.tasks ?? []).map((t: any) => <li key={t.id}>{t.text}</li>)}</ul>
                  </>
                ) : p.status === 'cited' ? <CitedAnswer m={m} messages={messages} failed={!!hlFailed?.has(m.id)} /> : <AnswerCard m={m} />}
                {(p.term_hints ?? []).map((h: any) => (
                  <p key={h.term} className="nt" style={{ margin: '4px 0 0' }}>‘{h.term}’은 지금은 쓰지 않는 용어예요. 현행 용어는 ‘{h.current}’이에요. {h.note}
                    {h.review_state !== 'reviewed' && <> <Chip tone="w">법무 검토 전</Chip></>}</p>
                ))}
              </BotSay>
            );
          case 'highlight':
            return null;  // 근거 인용 답변 카드 안에서 강조로 보여 준다
          case 'facts':
            return (
              <BotSay key={m.id} wide>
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
      {pendingText ? <><UserSay><span style={{ whiteSpace: 'pre-wrap' }}>{pendingText}</span></UserSay><BotTyping /></> : null}
    </>
  );
}
