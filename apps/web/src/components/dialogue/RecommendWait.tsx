import { useEffect, useRef, useState } from 'react';
import emblemUrl from '../../assets/brand/emblem.png';

/** 처음 읽는 추천 지시문처럼 오래 걸릴 것 같을 때만 보이는 안내(초). 그보다 짧으면 안내를 붙이지 않는다. */
const LONG_WAIT = 20;

/**
 * 2단계 추천을 기다리는 동안 추천 질문이 올 자리에 보이는 화면(시안 5판, 2026-12-14 사용자 승인·조문 이름 바뀜 표시는 뺌).
 * 서버가 예상 시간 3초 이상일 때만 '추천하고 있어요' 알림을 보내므로, 이 화면도 그때만 나온다.
 * 진행 선은 끝을 모르는 표시(예상 퍼센트를 꾸미지 않음), 경과 초는 실제 시간이다.
 */
export function RecommendWait({ title, actLabel, slot, expect, failed, onRetry }: {
  title: string; actLabel?: string; slot: 'duty' | 'charge'; expect?: number; failed?: boolean; onRetry?: () => void;
}) {
  const t0 = useRef(Date.now());
  const [sec, setSec] = useState(0);
  useEffect(() => {
    if (failed) return undefined;
    const t = window.setInterval(() => setSec(Math.floor((Date.now() - t0.current) / 1000)), 500);
    return () => window.clearInterval(t);
  }, [failed]);
  const what = slot === 'duty' ? '군인복무기본법의 조항을' : '별표의 공식 징계건명을';
  const m = actLabel?.match(/^(.*?)(\(.*\))$/);
  return (
    <div className="rw" role="status" aria-live="polite">
      <div className="rw-stage" aria-hidden="true"><img src={emblemUrl} alt="" /></div>
      <div className="rw-orn" aria-hidden="true" />
      <p className="rw-ttl">{title}</p>
      <p className="rw-dsc">
        {m ? <>{m[1]}<span className="rw-when">{m[2]}</span></> : actLabel ?? '이 일'}의 사실관계에 맞는<br />{what} 검토하고 있어요
      </p>
      {failed ? (
        <p className="rw-time">추천을 불러오지 못했어요.{onRetry && <> <button type="button" className="btn sm" onClick={onRetry}>다시 시도</button></>}</p>
      ) : (
        <>
          <div className="rw-line" aria-hidden="true"><i /></div>
          <p className="rw-time">{sec}초 지났어요</p>
          {(expect ?? 0) >= LONG_WAIT && <p className="rw-hint">처음에는 30~40초쯤 걸릴 수 있어요</p>}
        </>
      )}
    </div>
  );
}
