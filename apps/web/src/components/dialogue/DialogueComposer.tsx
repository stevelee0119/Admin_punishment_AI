import { useEffect, useRef, useState } from 'react';
import { ErrorBanner } from '../ui';

const MAX = 8000;

/**
 * 1~4단계 대화 입력창. Enter 전송, Shift+Enter 줄바꿈, 한글 조합 중 Enter는 보내지 않는다. 8,000자 상한.
 * 보내는 중에는 막는다(중복 전송 방지). 실패하면 문장을 그대로 두고 '다시 보내기'를 보여 준다.
 */
export function DialogueComposer({ disabled, placeholder, onSend, sending, error, focusKey }: {
  disabled?: boolean; placeholder: string; onSend: (text: string) => Promise<unknown>; sending: boolean; error: unknown; focusKey?: string;
}) {
  const [text, setText] = useState('');
  const ref = useRef<HTMLTextAreaElement>(null);
  const busy = useRef(false);
  useEffect(() => { if (!disabled) ref.current?.focus({ preventScroll: true }); }, [focusKey, disabled]);
  const over = text.length > MAX;
  async function submit() {
    if (!text.trim() || over || sending || busy.current || disabled) return;
    busy.current = true;
    try { await onSend(text); setText(''); } catch { /* 오류는 아래에 표시, 문장은 유지 */ } finally { busy.current = false; }
  }
  return (
    <div>
      {error ? <ErrorBanner error={error} /> : null}
      {error && text.trim() ? <div style={{ marginBottom: 6 }}><button type="button" className="btn sm" onClick={submit} disabled={sending}>다시 보내기</button></div> : null}
      <form className="cmp" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <label className="sr-only" htmlFor="dialogue-input">답변 입력</label>
        <textarea id="dialogue-input" ref={ref} rows={1} value={text} disabled={disabled || sending} placeholder={placeholder}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) { e.preventDefault(); submit(); }
          }} />
        {over && <span className="nt e-t" role="status">{text.length.toLocaleString()} / {MAX.toLocaleString()}자 — 나누어 입력해 주세요</span>}
        <button type="submit" className="send-btn" aria-label={sending ? '반영 중' : '보내기'} title="보내기 (Enter)" disabled={disabled || !text.trim() || over || sending}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7" /></svg>
        </button>
      </form>
    </div>
  );
}
