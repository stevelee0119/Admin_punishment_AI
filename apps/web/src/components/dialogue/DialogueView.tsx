import type { Case, Message } from '../../lib/types';
import { BotTyping, UserSay } from './Bubbles';
import { kindOf } from './messages';
import { AdviceTurn, AnswerTurn, AppliedTurn, DoneTurn, FactsTurn, IntroTurn, NoticeTurn, QuestionTurn } from './turns';

type Props = {
  c: Case; messages: Message[]; onUndo: (messageId: string) => void; undoError: Record<string, unknown>; undoing: boolean; onAdvance?: () => void;
  hlFailed?: Set<string>; onRetry?: (key: string) => void; pendingText?: string | null; onQuick?: (text: string) => void; sending?: boolean;
};

/** 1~10단계 대화(대본 §1): 시작 안내 → 질문 → 답 → 반영했어요[되돌리기] → 유의사항 → … → 단계 마무리[다음 단계로]. 메시지 종류마다 turns.tsx의 화면 하나. */
export function DialogueView({ c, messages, onUndo, undoError, undoing, onAdvance, hlFailed, onRetry, pendingText, onQuick, sending }: Props) {
  const closed = c.lifecycle !== 'active';
  const failed = (key: string) => !!hlFailed?.has(key);
  const shown = messages.filter((m) => kindOf(m) !== 'highlight');  // 강조는 근거 인용 답변 카드 안에서 보여 준다
  const last = shown[shown.length - 1];
  const now = last && kindOf(last) === 'question' && !closed ? last.id : undefined;  // 지금 답할 질문
  let num = 0;
  const turn = (m: Message, prev?: Message) => {
    const cont = !!prev && prev.role !== 'user' && kindOf(prev) !== 'notice' && kindOf(prev) !== 'user';
    switch (kindOf(m)) {
      case 'user': return <UserSay key={m.id}><span style={{ whiteSpace: 'pre-wrap' }}>{m.payload?.text}</span></UserSay>;
      case 'intro': return <IntroTurn key={m.id} m={m} />;
      case 'question': return <QuestionTurn key={m.id} m={m} cont={cont} num={++num} onQuick={m.id === now ? onQuick : undefined} sending={sending} />;
      case 'applied': return <AppliedTurn key={m.id} m={m} cont={cont} undoable={!closed} undoing={undoing} undoError={undoError[m.payload?.undo_message_id]} onUndo={onUndo} />;
      case 'advice': return <AdviceTurn key={m.id} m={m} cont={cont} />;
      case 'answer': return <AnswerTurn key={m.id} c={c} m={m} cont={cont} messages={messages} failed={failed} />;
      case 'facts': return <FactsTurn key={m.id} m={m} />;
      case 'notice': return <NoticeTurn key={m.id} m={m} failed={failed} onRetry={onRetry} waiting={!shown.some((x) => x.payload?.recommend_for === m.id)} />;
      case 'done': return <DoneTurn key={m.id} m={m} onAdvance={!closed && c.current_step === m.step ? onAdvance : undefined} />;
      default: return null;
    }
  };
  return (
    <>
      {shown.map((m, i) => turn(m, shown[i - 1]))}
      {pendingText ? <><UserSay><span style={{ whiteSpace: 'pre-wrap' }}>{pendingText}</span></UserSay><BotTyping /></> : null}
    </>
  );
}
