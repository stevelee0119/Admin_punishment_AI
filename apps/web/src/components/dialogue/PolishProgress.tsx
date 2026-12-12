import { useEffect, useRef, useState } from 'react';

/** 문장 하나를 다듬는 데 드는 예상 시간(초). Windows 실측 문장당 중앙값 약 4~5초(2026-12-11·12) + 여유. */
const SECONDS_PER_SENTENCE = 6;
/** 끝난 뒤 '정리가 끝났어요'를 보여 주는 시간(밀리초). */
const DONE_MS = 1200;

/** 예상 진행률(0~95%): 예상 시간에 가까워질수록 느려지고, 끝났다는 응답이 와야 100%가 된다. */
export function estimatedPercent(elapsedSec: number, count: number): number {
  const expected = Math.max(1, count) * SECONDS_PER_SENTENCE;
  return Math.min(95, 95 * (1 - Math.exp(-elapsedSec / expected * 1.6)));
}

/**
 * 1단계 마무리 'AI가 징계혐의사실 초안의 문장을 정리하고 있어요'를 화면 가운데 팝업으로 보인다(2026-12-12 사용자 요청).
 * 진행 막대는 문장 수로 계산한 예상 진행률이고(서버는 한 번에 정리해 중간 진행을 알려 주지 않음), 끝나면 100%를 잠깐 보인 뒤 저절로 닫힌다.
 */
export function PolishProgress({ active, count }: { active: boolean; count: number }) {
  const [shown, setShown] = useState(false);
  const [done, setDone] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const started = useRef(0);

  useEffect(() => {
    if (active) {
      started.current = Date.now();
      setShown(true); setDone(false); setElapsed(0);
      const t = window.setInterval(() => setElapsed((Date.now() - started.current) / 1000), 200);
      return () => window.clearInterval(t);
    }
    if (!shown) return undefined;
    setDone(true);
    const t = window.setTimeout(() => { setShown(false); setDone(false); }, DONE_MS);
    return () => window.clearTimeout(t);
  }, [active]);

  if (!shown) return null;
  const pct = done ? 100 : estimatedPercent(elapsed, count);
  return (
    <div className="pp-back" role="presentation">
      <div className="pp-box" role="alertdialog" aria-modal="true" aria-labelledby="pp-title" aria-describedby="pp-desc">
        <div className="pp-icon" aria-hidden="true">{done ? '✓' : <span className="pp-spin" />}</div>
        <h2 id="pp-title">{done ? '문장 정리가 끝났어요' : 'AI가 징계혐의사실 문장을 정리하고 있어요'}</h2>
        <p id="pp-desc">{done ? '오른쪽 초안에서 바뀐 곳(노란 표시)을 확인해 주세요.' : `문장 ${count}개를 다듬는 중이에요. 잠시만 기다려 주세요.`}</p>
        <div className="pp-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)} aria-label="정리 진행률">
          <i style={{ width: `${pct}%` }} />
        </div>
        <div className="pp-meta">
          <span>{Math.round(pct)}%</span>
          <span>{done ? '완료' : `${Math.floor(elapsed)}초 경과 · 예상 약 ${Math.max(1, count) * SECONDS_PER_SENTENCE}초`}</span>
        </div>
      </div>
    </div>
  );
}
