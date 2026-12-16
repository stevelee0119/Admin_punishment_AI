import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';
import type { Case, Message } from '../../lib/types';

/** 펼친 책 위를 돋보기가 천천히 오가는 그림(AI가 원문을 읽고 있음). 장식이라 낭독기에는 읽히지 않는다. */
function ReadingArt({ still }: { still?: boolean }) {
  return (
    <svg className={`axw-art${still ? ' still' : ''}`} viewBox="0 0 64 56" width="58" height="51" aria-hidden="true">
      <path d="M32 14c-6-5-15-6-24-4v34c9-2 18-1 24 4z" fill="#fff" stroke="#9FB2EA" strokeWidth="1.6" strokeLinejoin="round" />
      <path d="M32 14c6-5 15-6 24-4v34c-9-2-18-1-24 4z" fill="#fff" stroke="#9FB2EA" strokeWidth="1.6" strokeLinejoin="round" />
      <path d="M32 14v34" stroke="#9FB2EA" strokeWidth="1.6" />
      <g stroke="#C9D5F5" strokeWidth="2" strokeLinecap="round">
        <path d="M13 19h13M13 25h13M13 31h10M13 37h12" />
        <path d="M38 19h13M38 25h11M38 31h13M38 37h9" />
      </g>
      <path className="axw-hl" d="M38 25h11" stroke="#F5C542" strokeWidth="4" strokeLinecap="round" opacity=".75" />
      <g className="axw-glass">
        <circle cx="42" cy="26" r="7" fill="rgba(236,239,252,.55)" stroke="#3559E0" strokeWidth="2.4" />
        <path d="M47 31l6 6" stroke="#1B2A55" strokeWidth="3.4" strokeLinecap="round" />
      </g>
      <path className="axw-spark" d="M56 4l1.3 3.7L61 9l-3.7 1.3L56 14l-1.3-3.7L51 9l3.7-1.3z" fill="#B8892E" />
    </svg>
  );
}

/** AI 설명을 만드는 동안(2026-12-16, 시안 안 B 2026-12-17 사용자 승인·문구 지정): 설명이 붙을 자리에 상자를 미리 두고
 *  그림·안내·경과 초·'멈추기'. 글을 흘려 보이지는 않는다 — 설명은 다 만든 뒤 원문 대조 검사를 거쳐야 보인다. */
export function ExplainWait({ c, answer, refOnly }: { c: Case; answer: Message; refOnly: boolean }) {
  const [sec, setSec] = useState(0);
  const [stopping, setStopping] = useState(false);
  useEffect(() => {
    const t0 = Date.now();
    const id = setInterval(() => setSec(Math.floor((Date.now() - t0) / 1000)), 1000);
    return () => clearInterval(id);
  }, []);
  async function stop() {
    setStopping(true);
    try {
      await invoke('messages.explainCancel', { params: { caseId: c.id, messageId: answer.id }, body: {}, idempotencyKey: newKey() });
    } catch { setStopping(false); }
  }
  return (
    <div className="axw ax-wait" role="status">
      <ReadingArt />
      <div className="axw-body">
        <div className="axw-top">
          <p className="axw-ttl">AI 답변을 준비 중입니다. 잠시만 기다려 주세요.</p>
          <button type="button" className="btn sm" disabled={stopping} onClick={stop}>{stopping ? '멈추는 중…' : '멈추기'}</button>
        </div>
        <div className="axw-line" aria-hidden="true"><i /></div>
        <p className="axw-time">
          <span className="ax-sec" aria-label={`경과 ${sec}초`}>{sec}초</span> 지났어요 · 보통 20~40초 걸려요.{' '}
          {refOnly ? '아래 교재 원문은 지금 볼 수 있어요.' : '아래 원문과 강조 문장은 지금 볼 수 있어요.'}
        </p>
      </div>
    </div>
  );
}

/** 멈춘 설명: 원문·강조는 그대로 두고, 원하면 다시 만든다. */
export function ExplainStopped({ c, answer, refOnly }: { c: Case; answer: Message; refOnly: boolean }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  async function again() {
    setBusy(true);
    try {
      await invoke('messages.explain', { params: { caseId: c.id, messageId: answer.id }, body: { retry: true }, idempotencyKey: newKey() });
      await qc.invalidateQueries({ queryKey: ['messages', c.id] });
    } finally { setBusy(false); }
  }
  if (busy) return <ExplainWait c={c} answer={answer} refOnly={refOnly} />;
  return (
    <div className="axw stop">
      <ReadingArt still />
      <div className="axw-body">
        <div className="axw-top">
          <p className="axw-ttl">AI 답변 준비를 멈췄어요.</p>
          <button type="button" className="btn sm" disabled={busy} onClick={again}>다시 만들기</button>
        </div>
        <p className="axw-time">{refOnly ? '아래 교재 원문은 그대로 볼 수 있어요.' : '아래 원문과 강조 문장은 그대로 볼 수 있어요.'}</p>
      </div>
    </div>
  );
}
