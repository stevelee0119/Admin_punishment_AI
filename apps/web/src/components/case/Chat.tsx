import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { Message } from '../../lib/types';
import { Warn } from '../icons';
import { Chip, reviewLabel } from '../ui';


export function AnswerCard({ m }: { m: Message }) {
  const nav = useNavigate();
  const p = m.payload;
  return (
    <div>
      <div className="row" style={{ minHeight: 24 }}>
        <span className="w-t" style={{ display: 'flex', gap: 4, alignItems: 'center' }}><Warn /><b>답변 보류</b></span>
        <span className="nt">질문: {p.question}</span>
      </div>
      <p style={{ margin: '4px 0', fontSize: 14 }}>{p.text}</p>
      {p.related_articles?.length > 0 && (
        <ul style={{ margin: '4px 0', paddingLeft: 18, fontSize: 14 }}>
          {p.related_articles.map((a: any) => (
            <li key={a.id}>
              <button className="btn plain sm" style={{ padding: 0, minHeight: 0, textAlign: 'left' }} onClick={() => nav('/knowledge')}>
                {a.document_name} {a.article_locator}{a.title ? ` (${a.title})` : ''}
              </button>{' '}
              <Chip tone="w">{/참고|통계/.test(a.document_kind) ? a.document_kind : reviewLabel(a.review_state)}</Chip>
              <div className="nt">{a.snippet}</div>
            </li>
          ))}
        </ul>
      )}
      <p className="nt">{p.basis_note}</p>
    </div>
  );
}

/** 대화 표시. 사용자가 위로 스크롤해 읽는 중이면 새 메시지로 강제 이동하지 않는다(PRD §3.4). */
export function ChatTimeline({ messages, children }: { messages: Message[]; children?: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const [hasNew, setHasNew] = useState(false);
  const count = useRef(messages.length);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (messages.length > count.current) {
      if (atBottom.current) el.scrollTop = el.scrollHeight;
      else setHasNew(true);
    }
    count.current = messages.length;
  }, [messages.length]);
  useEffect(() => { const el = ref.current; if (el) el.scrollTop = el.scrollHeight; }, []);
  return (
    <div style={{ position: 'relative', flex: 1, minHeight: 0, display: 'flex' }}>
      <div className="tl" ref={ref} aria-live="polite" aria-relevant="additions"
        onScroll={(e) => { const el = e.currentTarget; atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; if (atBottom.current) setHasNew(false); }}>
        {children}
      </div>
      {hasNew && (
        <button className="btn sm pri" style={{ position: 'absolute', bottom: 8, left: '50%', transform: 'translateX(-50%)' }}
          onClick={() => { const el = ref.current!; el.scrollTop = el.scrollHeight; setHasNew(false); }}>새 메시지</button>
      )}
    </div>
  );
}
