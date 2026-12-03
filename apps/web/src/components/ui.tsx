import type { ReactNode } from 'react';
import { ApiError } from '../lib/api';
import { Check, Warn } from './icons';

export type Tone = 'brand' | 'ok' | 'w' | 'e';

export function Chip({ tone = 'brand', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={'chip' + (tone === 'brand' ? '' : ' ' + tone)}>{children}</span>;
}

/** 규칙 상태: 색 + 아이콘 + 문구를 함께 쓴다(PRD §3.2). */
export function StatusLabel({ status, width = 112 }: { status: string; width?: number }) {
  const map: Record<string, { cls: string; text: string; ok: boolean }> = {
    pass: { cls: 'ok-t', text: '확인됨', ok: true },
    fail: { cls: 'e-t', text: '미충족', ok: false },
    needs_confirmation: { cls: 'w-t', text: '확인 필요', ok: false },
    not_applicable: { cls: 'nt', text: '해당 없음', ok: true },
  };
  const s = map[status] || map.needs_confirmation;
  return (
    <span className={s.cls} style={{ width, display: 'flex', gap: 4, alignItems: 'center', flex: 'none' }}>
      {s.ok ? <Check /> : <Warn />}
      {s.text}
    </span>
  );
}

export function ErrorBanner({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  const e = error instanceof ApiError ? error : new ApiError(0, 'UNKNOWN', '알 수 없는 오류가 발생했습니다.');
  // 사용자가 직접 취소한 경우(저장 위치 선택 취소 등)는 오류가 아니므로 안내만 하고 오류 코드는 보이지 않는다(2026-12-02 사용자 의견).
  if (e.code === 'CANCELLED') return <p className="nt" role="status" style={{ margin: 0 }}>{e.message}</p>;
  return (
    <div className="banner e" role="alert">
      <Warn />
      <span style={{ flex: 1 }}>{e.message}{e.code && e.code !== 'UNKNOWN' && <span className="nt" style={{ marginLeft: 6, fontSize: 12 }}>(오류 코드: {e.code})</span>}</span>
      {onRetry && (e.retryable || e.status >= 500 || e.status === 409) && (
        <button type="button" className="btn sm" onClick={onRetry}>다시 시도</button>
      )}
    </div>
  );
}

export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div aria-busy="true" aria-label="불러오는 중" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {Array.from({ length: lines }, (_, i) => <div key={i} className="skel" style={{ width: `${90 - i * 12}%` }} />)}
    </div>
  );
}

export function reviewLabel(state: string) {
  return state === 'reviewed' ? '검토 완료' : state === 'under_review' ? '검토 전 원문' : state === 'draft' ? '검토 대기' : state;
}
