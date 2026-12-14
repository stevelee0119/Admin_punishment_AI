import { useEffect, useRef, useState } from 'react';
import { ThumbsUpSoldier } from '../illustrations';

/** 문장 하나를 다듬는 데 드는 예상 시간(초). Windows 실측 문장당 중앙값 약 4~5초(2026-12-11·12) + 여유. */
const SECONDS_PER_SENTENCE = 6;
/** 같은 징계건명 사실 묶기(2단계 마지막, 2026-12-14): AI 없이 항 배치만 바꾸므로 사실 하나에 1초로 잡는다. */
const SECONDS_PER_FACT = 1;

/** 팝업 종류: 1단계 문장 정리 · 2단계 같은 징계건명 사실 정리. 같은 흐름(알림 → 요청 → 결과)을 쓴다. */
export type ProgressMode = 'polish' | 'group';
const TEXT: Record<ProgressMode, { busy: string; done: string; unit: string; doing: (n: number) => string; doneText: string; per: number }> = {
  polish: { busy: 'AI가 징계혐의사실 문장을 정리하고 있어요', done: '문장 정리가 끝났어요', unit: '문장',
    doing: (n) => `문장 ${n}개를 다듬는 중이에요. 잠시만 기다려 주세요.`, doneText: '오른쪽 초안에서 바뀐 곳(노란 표시)을 확인해 주세요.', per: SECONDS_PER_SENTENCE },
  group: { busy: '같은 징계건명의 사실을 한 항으로 정리하고 있어요', done: '사실관계 정리가 끝났어요', unit: '사실',
    doing: (n) => `징계건명이 같은 사실 ${n}개를 한 항으로 묶는 중이에요.`, doneText: '오른쪽 초안에서 묶인 항(가., 나.)을 확인해 주세요.', per: SECONDS_PER_FACT },
};
/** 끝난 뒤 '정리가 끝났어요'를 보여 주는 시간(밀리초). */
const DONE_MS = 1200;
/** 고칠 곳이 없을 때 캐릭터 화면을 보여 주는 시간(밀리초, 2026-12-14 사용자 지정 '3초 정도'). */
export const PERFECT_MS = 3000;

/** 정리 결과: 다듬음 · 고칠 곳 없음(AI가 모든 문장을 그대로 둠) · 그대로 둠(검사에 걸리거나 AI가 답하지 못함). */
export type PolishResult = 'changed' | 'perfect' | 'kept';

/** 예상 진행률(0~95%): 예상 시간에 가까워질수록 느려지고, 끝났다는 응답이 와야 100%가 된다. */
export function estimatedPercent(elapsedSec: number, count: number, perItem: number = SECONDS_PER_SENTENCE): number {
  const expected = Math.max(1, count) * perItem;
  return Math.min(95, 95 * (1 - Math.exp(-elapsedSec / expected * 1.6)));
}

/**
 * 1단계 마무리 'AI가 징계혐의사실 초안의 문장을 정리하고 있어요'를 화면 가운데 팝업으로 보인다(2026-12-12 사용자 요청).
 * 진행 막대는 문장 수로 계산한 예상 진행률이고(서버는 한 번에 정리해 중간 진행을 알려 주지 않음), 끝나면 100%를 잠깐 보인 뒤 저절로 닫힌다.
 */
export function PolishProgress({ active, count, result, mode = 'polish' }: { active: boolean; count: number; result?: PolishResult; mode?: ProgressMode }) {
  const T = TEXT[mode];
  const [shown, setShown] = useState(false);
  const [done, setDone] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const started = useRef(0);
  const lastCount = useRef(count);
  if (active) lastCount.current = count;
  const perfect = done && mode === 'polish' && result === 'perfect';
  const close = () => { setShown(false); setDone(false); };

  useEffect(() => {
    if (active) {
      started.current = Date.now();
      setShown(true); setDone(false); setElapsed(0);
      const t = window.setInterval(() => setElapsed((Date.now() - started.current) / 1000), 200);
      return () => window.clearInterval(t);
    }
    if (!shown) return undefined;
    setDone(true);
    return undefined;
  }, [active]);

  // 끝난 뒤 저절로 닫힘: 고칠 곳이 없으면 캐릭터 화면을 3초, 그 밖에는 완료를 잠깐(결과가 뒤늦게 오면 그때부터 다시 셈)
  useEffect(() => {
    if (!done) return undefined;
    const t = window.setTimeout(close, perfect ? PERFECT_MS : DONE_MS);
    return () => window.clearTimeout(t);
  }, [done, perfect]);

  // 캐릭터 화면은 Esc·Enter로 바로 닫는다
  useEffect(() => {
    if (!perfect) return undefined;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' || e.key === 'Enter') { e.preventDefault(); close(); } };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [perfect]);

  if (!shown) return null;
  const n = Math.max(1, lastCount.current);
  if (perfect) {
    return (
      <div className="pp-back" role="presentation" onClick={close}>
        <div className="pp-ok" role="alertdialog" aria-modal="true" aria-labelledby="pp-title" aria-describedby="pp-desc" onClick={(e) => e.stopPropagation()}>
          <div className="pp-hero">
            <ThumbsUpSoldier width={150} />
            <span className="pp-spark" style={{ left: 150, top: 22 }} aria-hidden="true">✦</span>
            <span className="pp-spark" style={{ right: 36, top: 30, animationDelay: '.5s' }} aria-hidden="true">✦</span>
            <span className="pp-spark sm" style={{ right: 26, top: 150, animationDelay: '.9s' }} aria-hidden="true">✦</span>
            <span className="pp-spark sm" style={{ left: 160, top: 172, animationDelay: '1.2s' }} aria-hidden="true">✦</span>
            <div className="pp-say"><b>수정할 게 없네요~!</b><span>완벽하십니다 👍</span></div>
            <div className="pp-chk" aria-hidden="true">✓</div>
          </div>
          <div className="pp-okbody">
            <h2 id="pp-title">문장 정리가 끝났어요</h2>
            <p id="pp-desc">AI가 살펴봤는데 고칠 곳이 없었어요. 초안 문장을 그대로 씁니다.</p>
            <div className="pp-chips"><span>문장 {n}개 확인</span><span>고칠 곳 0곳</span></div>
            <div className="pp-cd" aria-hidden="true"><i style={{ animationDuration: `${PERFECT_MS}ms` }} /></div>
            <div className="pp-cdt"><span>잠시 뒤 자동으로 닫혀요</span><button type="button" className="linkish" onClick={close} autoFocus>바로 닫기</button></div>
          </div>
        </div>
      </div>
    );
  }
  const pct = done ? 100 : estimatedPercent(elapsed, n, T.per);
  const doneText = mode === 'group' && result === 'kept' ? '그사이 징계건명이 바뀌어 묶을 사실이 없었어요.'
    : result === 'kept' ? '고칠 곳이 확인되지 않아 처음 문장을 그대로 두었어요.' : T.doneText;
  return (
    <div className="pp-back" role="presentation">
      <div className="pp-box" role="alertdialog" aria-modal="true" aria-labelledby="pp-title" aria-describedby="pp-desc">
        <div className="pp-icon" aria-hidden="true">{done ? '✓' : <span className="pp-spin" />}</div>
        <h2 id="pp-title">{done ? T.done : T.busy}</h2>
        <p id="pp-desc">{done ? doneText : T.doing(n)}</p>
        <div className="pp-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)} aria-label="정리 진행률">
          <i style={{ width: `${pct}%` }} />
        </div>
        <div className="pp-meta">
          <span>{Math.round(pct)}%</span>
          <span>{done ? '완료' : `${Math.floor(elapsed)}초 경과 · 예상 약 ${Math.max(1, Math.round(n * T.per))}초`}</span>
        </div>
      </div>
    </div>
  );
}
