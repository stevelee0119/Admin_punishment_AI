import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';
import type { Case, Message } from '../../lib/types';

/** 입체로 펼친 법전(2026-12-17 사용자 결정: 시안 1안 + 4안 글꼴, 책이 입체로 보이고 책장이 실제로 넘어감).
 *  CSS 3D(원근·Y축 회전)로 그린다: 남색 표지 위에 두툼한 책장 묶음, 오른쪽 책장이 책등을 축으로 차례로 넘어가고 금색 가름끈이 걸려 있다.
 *  still이면 넘기지 않는다(멈춘 뒤). 장식이라 낭독기에는 읽히지 않는다. */
function Book3D({ still }: { still?: boolean }) {
  if (still) {
    // 멈춘 뒤: 책을 덮어 둔다(가름끈이 삐져나온 덮인 법전) — 멈췄다는 것을 그림으로 보인다
    return (
      <div className="bk3 closed" aria-hidden="true">
        <div className="bk3-book">
          <div className="bk3-block" />
          <div className="bk3-lid"><i /></div>
          <div className="bk3-tail" />
        </div>
        <div className="bk3-shadow" />
      </div>
    );
  }
  return (
    <div className="bk3" aria-hidden="true">
      <div className="bk3-book">
        <div className="bk3-cover" />
        <div className="bk3-side bk3-l"><i /></div>
        <div className="bk3-side bk3-r"><i /><b /></div>
        {[0, 1, 2].map((n) => (
          <div key={n} className="bk3-leaf" style={{ animationDelay: `${n * 1.1}s` }}><span className="bk3-front" /><span className="bk3-back" /></div>
        ))}
        <div className="bk3-ribbon" />
      </div>
      <div className="bk3-shadow" />
    </div>
  );
}

/** 이 답변이 찾은 근거 조문 이름(최대 3개). 화면에서 차례로 빛나지만 빛나는 순서는 장식이다(실제로 읽는 순서를 알리지 않음). */
function sourceNames(answer: Message): string[] {
  const names = ((answer.payload?.sources ?? []) as any[]).map((x) => `${x.document_name ?? ''} ${x.article_locator ?? ''}`.trim()).filter(Boolean);
  return [...new Set(names)].slice(0, 3);
}

const STOP_ICON = <svg viewBox="0 0 16 16" width="11" height="11" aria-hidden="true"><rect x="3" y="3" width="10" height="10" rx="2" fill="currentColor" /></svg>;
const AGAIN_ICON = <svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><path d="M13 8a5 5 0 1 1-1.6-3.7M13 2.5v3h-3" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>;

/** AI 설명을 만드는 동안(2026-12-16, 화면은 시안 2판 5안 '읽는 조문' 2026-12-17 사용자 결정, 문구 사용자 지정): 설명이 붙을 자리에
 *  입체 책(책장 넘김)·안내·근거 조문 이름표·경과 초·'멈추기'. 글을 흘려 보이지는 않는다 — 설명은 다 만든 뒤 원문 대조 검사를 거쳐야 보인다. */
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
  const names = sourceNames(answer);
  return (
    <div className="axw ax-wait" role="status">
      <Book3D />
      <div>
        <p className="axw-ttl">AI 답변을 준비 중입니다. 잠시만 기다려 주세요.</p>
        <p className="axw-sub">{refOnly ? '찾은 교재 대목을 읽고 설명을 정리하고 있어요' : '찾은 조문을 읽고 설명을 정리하고 있어요'}</p>
      </div>
      {names.length > 0 && <ul className="axw-chips" aria-label="읽고 있는 근거">{names.map((n, i) => <li key={n} style={{ animationDelay: `${i * 1.5}s` }}>{n}</li>)}</ul>}
      <div className="axw-foot">
        <p className="axw-time"><span className="ax-sec" aria-label={`경과 ${sec}초`}>{sec}초</span> 지났어요 · 보통 20~40초</p>
        <button type="button" className="axw-btn stop" disabled={stopping} onClick={stop}>{STOP_ICON}{stopping ? '멈추는 중…' : '멈추기'}</button>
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
      <Book3D still />
      <div>
        <p className="axw-ttl">AI 답변 준비를 멈췄어요.</p>
        <p className="axw-sub">{refOnly ? '교재 원문은 아래에 그대로 있어요.' : '원문은 아래에 그대로 있어요.'}</p>
      </div>
      <div className="axw-foot">
        <p className="axw-time">필요하면 언제든 다시 만들 수 있어요.</p>
        <button type="button" className="axw-btn again" disabled={busy} onClick={again}>{AGAIN_ICON}다시 만들기</button>
      </div>
    </div>
  );
}
