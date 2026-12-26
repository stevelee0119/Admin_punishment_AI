import { useEffect, useRef, useState } from 'react';
import { ErrorBanner } from '../ui';
import { useUi } from '../../lib/store';

const MAX = 8000;
/** 주민등록번호 꼴. 군번('06-10129')·날짜·전화번호는 걸리지 않는다. */
export const RRN = /(?<!\d)\d{6}\s?-\s?[1-8]\d{6}(?!\d)/;

/**
 * 1~4단계 대화 입력창. Enter 전송, Shift+Enter 줄바꿈, 한글 조합 중 Enter는 보내지 않는다. 8,000자 상한.
 * 보내는 중에는 막는다(중복 전송 방지). 실패하면 문장을 그대로 두고 '다시 보내기'를 보여 준다.
 * 보내는 중에도 입력창을 disabled로 바꾸지 않고 readOnly로 둔다: disabled가 되면 브라우저가 포커스를 빼앗아
 * 답할 때마다 입력창을 다시 눌러야 했다(2026-12-02 사용자 의견). 사용자가 일부러 다른 곳을 누른 경우에는 되돌리지 않는다.
 */
export function DialogueComposer({ disabled, placeholder, onSend, sending, error, focusKey, onStop, stopState = 'idle', stopped }: {
  disabled?: boolean; placeholder: string; onSend: (text: string) => Promise<unknown>; sending: boolean; error: unknown; focusKey?: string;
  onStop?: () => void; stopState?: 'idle' | 'stopping' | 'late'; stopped?: boolean;
}) {
  const [text, setText] = useState('');
  const fillHint = useUi((u) => u.fillHint);
  // placeholder '답변 입력 (예: …)'에서 예시 문장만 뽑는다.
  const example = /\(예: (.+)\)\s*$/.exec(placeholder)?.[1]?.trim() ?? '';
  const ref = useRef<HTMLTextAreaElement>(null);
  const busy = useRef(false);
  // 포커스가 갈 곳이 없을 때(문서 본문)나 이미 입력창에 있을 때만 입력창으로 되돌린다. 다른 단추·칸에 있으면 그대로 둔다.
  const refocus = () => {
    const el = ref.current;
    const a = document.activeElement;
    if (el && !el.disabled && (a === null || a === document.body || a === el)) el.focus({ preventScroll: true });
  };
  useEffect(() => { if (!disabled) refocus(); }, [focusKey, disabled]);
  // 답이 와서 보내기가 끝나면(sending: true → false) 입력창에 그대로 머문다.
  useEffect(() => { if (!sending && !disabled) refocus(); }, [sending, disabled]);
  const over = text.length > MAX;
  // 보내기 단추는 0.6초 뒤 '멈추기'로 바뀐다: 규칙으로 바로 끝나는 답에서 깜박이거나, 보내기를 두 번 눌러 멈추는 일이 없게(2026-12-26)
  const [canStop, setCanStop] = useState(false);
  useEffect(() => {
    if (!sending || !onStop) { setCanStop(false); return; }
    const id = setTimeout(() => setCanStop(true), 600);
    return () => clearTimeout(id);
  }, [sending, !onStop]);
  // 주민등록번호 꼴(여섯 자리-일곱 자리, 뒷자리 첫 숫자 1~8)이 있으면 보내기 전에 한 번 알린다
  // (2026-12-25, 공공 AI 서비스 UI/UX 가이드라인 UJ 2-2-c: 민감정보가 입력되면 전송 전에 경고). 같은 글로 다시 보내면 보낸다.
  const [warned, setWarned] = useState<string | null>(null);
  const hasRrn = RRN.test(text);
  async function submit() {
    if (!text.trim() || over || sending || busy.current || disabled) return;
    if (hasRrn && warned !== text) { setWarned(text); return; }
    busy.current = true;
    try { await onSend(text); setText(''); useUi.getState().setFillHint(null); } catch { /* 오류는 아래에 표시, 문장은 유지 */ } finally { busy.current = false; }
  }
  return (
    <div>
      {error ? <ErrorBanner error={error} /> : null}
      {fillHint && !disabled ? (
        <p className="nt fill-hint" role="status" style={{ margin: '0 0 6px' }}>
          보완할 항목: <b>{fillHint}</b> — 이 내용을 대화로 알려 주세요.{' '}
          <button type="button" className="btn plain sm" style={{ padding: 0, minHeight: 0 }} onClick={() => useUi.getState().setFillHint(null)}>닫기</button>
        </p>
      ) : null}
      {hasRrn && warned === text && !disabled ? (
        <p className="nt w-t pii-warn" role="alert">
          주민등록번호로 보이는 숫자가 있어요. 이 프로그램에는 주민등록번호를 적지 않아요(문서에도 쓰이지 않아요). 지우고 보내 주세요. 주민등록번호가 아니라면 한 번 더 보내면 그대로 보내요.
        </p>
      ) : null}
      {stopped && !sending ? <p className="nt" role="status" style={{ margin: '0 0 6px' }}>멈췄어요. 이 말은 저장하지 않았어요.{text.trim() ? ' 고쳐서 다시 보내거나 지워 주세요.' : ''}</p> : null}
      {sending && stopState === 'late' ? <p className="nt" role="status" style={{ margin: '0 0 6px' }}>이미 반영하고 있어 끝까지 처리할게요. 되돌리려면 ‘취소해 주세요’라고 말씀해 주세요.</p> : null}
      {error && text.trim() ? <div style={{ marginBottom: 6 }}><button type="button" className="btn sm" onClick={submit} disabled={sending}>다시 보내기</button></div> : null}
      <form className="cmp" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <label className="sr-only" htmlFor="dialogue-input">답변 입력</label>
        {example && <span id="dialogue-tab-hint" className="sr-only">Tab 키를 누르면 예시 답변 "{example}"이 입력창에 채워집니다.</span>}
        <textarea id="dialogue-input" ref={ref} rows={1} value={text} disabled={disabled} readOnly={sending} aria-busy={sending || undefined} placeholder={placeholder} aria-describedby={example ? "dialogue-tab-hint" : undefined}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            // Tab: 입력창이 비어 있으면 연하게 보이는 예시 답변을 실제 글로 채운다(그대로 보내거나 고쳐 쓰기, 2026-12-02 사용자 의견).
            // 이미 글이 있거나 예시가 없으면 Tab은 원래대로 다음 칸으로 이동한다.
            if (e.key === 'Tab' && !e.shiftKey && !text && example && !sending) { e.preventDefault(); setText(example); return; }
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) { e.preventDefault(); submit(); }
          }} />
        {!text && example && !disabled && <span className="tab-hint" aria-hidden="true">Tab 예시 넣기</span>}
        {over && <span className="nt e-t" role="status">{text.length.toLocaleString()} / {MAX.toLocaleString()}자 — 나누어 입력해 주세요</span>}
        {canStop ? (
          <button type="button" className="send-btn stop" aria-label={stopState === 'stopping' ? '멈추는 중' : '멈추기'} title="멈추기" disabled={stopState !== 'idle'} onClick={onStop}>
            <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><rect x="3" y="3" width="10" height="10" rx="2" fill="currentColor" /></svg>
          </button>
        ) : (
        <button type="submit" className="send-btn" aria-label={sending ? '반영 중' : '보내기'} title="보내기 (Enter)" disabled={disabled || !text.trim() || over || sending}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7" /></svg>
        </button>
        )}
      </form>
    </div>
  );
}
