import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { Case, GuideItem, Message } from '../../lib/types';
import { Check, Warn } from '../icons';
import { Chip, ErrorBanner, reviewLabel } from '../ui';
import { useIdemMutation, useRefreshCase } from './hooks';
import { BotSay, UserSay } from './GuidedConversation';

const MAX = 8000;
const DATE_MODE: Record<string, string> = { exact: '단일일', range: '기간', free_text: '자유 서술', unknown: '모름' };
const shown = (path: string, v: string) => (path.endsWith('/date_mode') ? DATE_MODE[v] ?? v : v);

function CandidateCard({ c, m }: { c: Case; m: Message }) {
  const p = m.payload;
  const refresh = useRefreshCase(c.id);
  const pending = p.status === 'pending';
  const [sel, setSel] = useState<Record<string, boolean>>(() => Object.fromEntries(p.fields.map((f: any) => [f.id, true])));
  const [editing, setEditing] = useState(false);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const confirm = useIdemMutation<void, any>('candidates.confirm', () => ({
    params: { caseId: c.id, candidateSetId: p.candidate_set_id },
    body: {
      expected_revision: c.revision,
      accepted_field_ids: p.fields.filter((f: any) => sel[f.id]).map((f: any) => f.id),
      edited_values: Object.fromEntries(Object.entries(edits).filter(([k, v]) => sel[k] && v !== p.fields.find((f: any) => f.id === k)?.proposed_value)),
    },
  }), refresh);
  const reject = useIdemMutation<void, any>('candidates.reject', () => ({ params: { caseId: c.id, candidateSetId: p.candidate_set_id }, body: {} }), refresh);
  const anySel = Object.values(sel).some(Boolean);
  return (
    <div>
      <div className="row" style={{ minHeight: 24 }}>
        <b>{p.text}</b><span className="sp" />
        {p.model_kind === 'mock' && <Chip tone="w">개발용 Mock 추출</Chip>}
        {p.model_kind === 'rule' && <Chip tone="brand">규칙 기반 추출</Chip>}
        {p.model_kind === 'kanana' && <Chip tone="brand">Kanana 추출(확인 필요)</Chip>}
        {p.model_kind === 'rule+kanana' && <Chip tone="brand">규칙+Kanana 추출(확인 필요)</Chip>}
        {!pending && <Chip tone={p.status === 'accepted' ? 'ok' : 'brand'}>{p.status === 'accepted' ? '반영함' : p.status === 'rejected' ? '반영하지 않음' : '기간 지남'}</Chip>}
      </div>
      <p className="nt">{p.notice}</p>
      <dl style={{ margin: '6px 0 8px' }}>
        {p.fields.map((f: any) => (
          <div className="row" key={f.id} style={{ alignItems: 'flex-start' }}>
            <dt style={{ width: 80, paddingTop: 2 }}>{f.label}</dt>
            <dd>
              {pending ? (
                <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                  <input type="checkbox" checked={!!sel[f.id]} onChange={(e) => setSel({ ...sel, [f.id]: e.target.checked })} />
                  {editing && sel[f.id]
                    ? <input className="inp" aria-label={`${f.label} 수정`} value={edits[f.id] ?? f.proposed_value} onChange={(e) => setEdits({ ...edits, [f.id]: e.target.value })} />
                    : <span>{f.old_value ? <><s className="nt">{shown(f.path, f.old_value)}</s> → </> : null}{shown(f.path, f.proposed_value)}</span>}
                </label>
              ) : (
                <span className={f.disposition === 'rejected' ? 'nt' : ''}>{shown(f.path, f.proposed_value)} {f.disposition === 'rejected' ? '(반영 안 함)' : ''}</span>
              )}
              <div className="nt">원문: “{f.source_quote}”</div>
            </dd>
          </div>
        ))}
      </dl>
      {p.unanswered_fields?.length > 0 && pending && <p className="nt w-t">찾지 못한 항목: {p.unanswered_fields.join(', ')} — 입력 카드에서 직접 입력해 주세요.</p>}
      {(confirm.error || reject.error) ? <ErrorBanner error={confirm.error || reject.error} /> : null}
      {pending && (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button className="btn pri" disabled={!anySel || confirm.isPending} onClick={() => confirm.mutate()}>{editing ? '수정한 값 반영' : '선택한 값 반영'}</button>
          {!editing && <button className="btn" onClick={() => setEditing(true)}>수정 후 반영</button>}
          <button className="btn" disabled={reject.isPending} onClick={() => reject.mutate()}>반영하지 않기</button>
        </div>
      )}
    </div>
  );
}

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

export function Bubble({ c, m }: { c: Case; m: Message }) {
  if (m.type === 'user_text') return <UserSay>{m.payload.text}</UserSay>;
  if (m.type === 'candidate_review') return <BotSay wide><CandidateCard c={c} m={m} /></BotSay>;
  if (m.type === 'answer') return <BotSay wide><AnswerCard m={m} /></BotSay>;
  if (m.type === 'system_notice') {
    const tone = m.payload.level === 'success' ? 'ok-t' : m.payload.level === 'warning' ? 'w-t' : 'nt';
    return <p className={'nt ' + tone} style={{ display: 'flex', gap: 4, alignItems: 'center', fontSize: 13 }}>{m.payload.level === 'success' ? <Check /> : <Warn />}{m.payload.text}</p>;
  }
  return <BotSay><p style={{ margin: 0 }}>{m.payload.text}</p></BotSay>;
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

/** Enter 전송, Shift+Enter 줄바꿈, 한국어 IME 조합 중 Enter는 전송하지 않는다. 8,000자 상한. */
export function ChatComposer({ c, step, disabled, guideItem: item }: { c: Case; step: number; disabled?: boolean; guideItem?: GuideItem }) {
  const guideItem = item?.id;
  const inputRef = useRef<HTMLTextAreaElement>(null);
  // 새 질문이 나오면 입력창으로 바로 답할 수 있게 초점을 옮긴다.
  useEffect(() => { if (guideItem && !disabled) inputRef.current?.focus({ preventScroll: true }); }, [guideItem, disabled]);
  const refresh = useRefreshCase(c.id);
  const [text, setText] = useState('');
  const [mode, setMode] = useState<'auto' | 'facts' | 'question'>('auto');
  const [tools, setTools] = useState(false);
  const send = useIdemMutation<string, any>('messages.post', (t) => ({ params: { caseId: c.id }, body: { text: t, mode, step, ...(guideItem ? { guide_item: guideItem } : {}) } }), () => { setText(''); refresh(); });
  const over = text.length > MAX;
  const submit = () => { if (text.trim() && !over && !send.isPending) send.mutate(text); };
  return (
    <div>
      {send.error ? <ErrorBanner error={send.error} onRetry={submit} /> : null}
      {tools && (
        <div className="card" style={{ marginBottom: 6, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <span className="nt">입력 방식</span>
          {([['auto', '자동 구분'], ['facts', '사건정보 입력'], ['question', '질문하기']] as const).map(([k, l]) => (
            <label key={k} style={{ display: 'flex', gap: 4, alignItems: 'center', fontSize: 14 }}>
              <input type="radio" name="mode" checked={mode === k} onChange={() => setMode(k)} />{l}
            </label>
          ))}
          <span className="nt">칸에 직접 입력하려면 질문 아래 ‘입력 카드로 입력’을 누르세요.</span>
        </div>
      )}
      <form className="cmp" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <label className="sr-only" htmlFor="composer">질문하거나 사건 정보를 입력</label>
        <textarea
          id="composer"
          ref={inputRef}
          rows={1}
          value={text}
          disabled={disabled}
          placeholder={item?.chat && item.hint ? `답변 입력 — ${item.hint}` : '답변이나 궁금한 점을 입력하세요. Enter 전송, Shift+Enter 줄바꿈'}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
              e.preventDefault();
              submit();
            }
          }}
        />
        {over && <span className="nt e-t" role="status">{text.length.toLocaleString()} / {MAX.toLocaleString()}자 — 나누어 입력해 주세요</span>}
        <button type="button" className="btn sm" aria-expanded={tools} onClick={() => setTools(!tools)}>입력 도구</button>
        <button type="submit" className="btn sm pri" disabled={!text.trim() || over || send.isPending}>{send.isPending ? '정리 중…' : '보내기'}</button>
      </form>
    </div>
  );
}
