import { useState, type ReactElement } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';
import type { Case, Message } from '../../lib/types';
import { ErrorBanner } from '../ui';

/** AI 설명 사용자 검증(2026-12-02 사용자 요청): 맞음/틀림을 기록하고, 틀렸으면 바른 해석을 적어 '검토된 해석' 메모로 저장할 수 있다.
 *  저장한 메모는 같은 조문이 근거로 찾아질 때 함께 보이고 AI 설명의 근거가 된다. 기록은 이 PC의 암호화 저장소에만 남는다. */
export function ExplainReview({ c, answer, feedback }: { c: Case; answer: Message; feedback?: { verdict: string; note_id?: string | null } }) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<'idle' | 'wrong'>('idle');
  const [note, setNote] = useState('');
  const [save, setSave] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  if (feedback) {
    return <p className="ax-fb-done nt">{feedback.verdict === 'right' ? '맞다고 확인해 주셨어요.' : '틀린 곳이 있다고 기록했어요.'}
      {feedback.note_id ? ' 적어 주신 해석을 메모로 저장해, 다음부터 같은 조문이 찾아지면 근거로 함께 보여요.' : ''}</p>;
  }
  async function send(verdict: 'right' | 'wrong') {
    setBusy(true); setErr(null);
    try {
      await invoke('messages.feedback', { params: { caseId: c.id, messageId: answer.id },
        body: { verdict, note: verdict === 'wrong' ? note : '', save_note: verdict === 'wrong' && save && note.trim().length >= 10 }, idempotencyKey: newKey() });
      await qc.invalidateQueries({ queryKey: ['messages', c.id] });
    } catch (e) { setErr(e); } finally { setBusy(false); }
  }
  return (
    <div className="ax-fb">
      {mode === 'idle' ? (
        <div className="ax-fb-row">
          <span className="nt">이 설명을 확인하셨나요?</span>
          <button type="button" className="btn sm" disabled={busy} onClick={() => send('right')}>설명이 맞아요</button>
          <button type="button" className="btn sm" disabled={busy} onClick={() => setMode('wrong')}>틀린 곳이 있어요</button>
        </div>
      ) : (
        <div className="ax-fb-form">
          <label className="nt" htmlFor={`fb-${answer.id}`}>바른 해석(선택, 원문 근거와 함께 적어 주세요)</label>
          <textarea id={`fb-${answer.id}`} className="ti" rows={3} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="예: 처분 전의 공적은 이미 그 처분에서 고려되었으므로 새 징계에서 다시 감경 사유로 쓸 수 없다(징계령 제20조제1항 단서)." />
          <label className="ax-fb-chk"><input type="checkbox" checked={save} onChange={(e) => setSave(e.target.checked)} />
            해석 메모로 저장해 다음 답변의 근거로 쓰기(10자 이상)</label>
          <div className="ax-fb-row">
            <button type="button" className="btn sm pri" disabled={busy} onClick={() => send('wrong')}>기록하기</button>
            <button type="button" className="btn sm plain" disabled={busy} onClick={() => setMode('idle')}>취소</button>
          </div>
        </div>
      )}
      {err ? <ErrorBanner error={err} /> : null}
    </div>
  );
}

/** 보류한 설명에서 검사에 걸린 부분(근거 밖 숫자·금지 단정·법적 판단)을 표시한다. */
export function markFlags(text: string, flags: string[]) {
  const parts: (string | ReactElement)[] = [];
  let rest = text;
  let k = 0;
  for (const f of flags.filter(Boolean)) {
    const i = rest.indexOf(f.replace(/…$/, '').slice(0, 60));
    if (i < 0) continue;
    const len = Math.min(f.length, rest.length - i);
    parts.push(rest.slice(0, i), <mark key={k++} className="ax-flag">{rest.slice(i, i + len)}</mark>);
    rest = rest.slice(i + len);
  }
  parts.push(rest);
  return parts;
}
