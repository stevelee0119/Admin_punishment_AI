import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';
import type { Case, Message } from '../../lib/types';

/** AI 설명을 만드는 동안(2026-12-16): 경과 시간과 '설명 멈추기'. 글을 흘려 보이지는 않는다 — 설명은 다 만든 뒤 원문 대조 검사를 거쳐야 보인다. */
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
    <p className="nt ax-wait" role="status" style={{ margin: '4px 0 0' }}>
      {refOnly ? '설명 정리 중… (아래 교재 원문은 먼저 볼 수 있어요)' : '설명 정리 중… (아래 원문과 강조 문장은 먼저 볼 수 있어요)'}
      <span className="ax-sec" aria-label={`경과 ${sec}초`}> {sec}초</span>
      <button type="button" className="btn sm" style={{ marginLeft: 8 }} disabled={stopping} onClick={stop}>
        {stopping ? '멈추는 중…' : '설명 멈추기'}
      </button>
    </p>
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
    <p className="nt" style={{ margin: '4px 0 0' }}>
      AI 설명 만들기를 멈췄어요. 아래 원문은 그대로 볼 수 있어요.
      <button type="button" className="btn sm" style={{ marginLeft: 8 }} disabled={busy} onClick={again}>
        설명 다시 만들기
      </button>
    </p>
  );
}
