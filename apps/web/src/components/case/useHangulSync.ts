import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';
import type { Case } from '../../lib/types';

/** 한글로 연 사본이 있는 사건(이 화면이 켜져 있는 동안). '한글에서 수정'을 누르면 더한다. */
const watched = new Set<string>();
const listeners = new Set<() => void>();
export function watchHangul(caseId: string) {
  watched.add(caseId);
  listeners.forEach((f) => f());
}

/** 저장 확인 간격(밀리초). 서버는 파일 수정 시각만 보고, 바뀌었을 때만 읽는다. */
export const SYNC_MS = 3000;

/**
 * 한글에서 저장하면 우측 초안·사건 정보에 반영(2026-12-12 사용자 요청): 한글로 연 사본이 있는 동안 몇 초마다 저장 여부를 묻는다.
 * 반영되면 사건·대화·초안을 다시 불러온다. 서버가 지켜볼 사본이 없다고 하면(watching 0) 멈춘다.
 */
export function useHangulSync(c: Case, step: number) {
  const qc = useQueryClient();
  const [on, setOn] = useState(() => watched.has(c.id));
  useEffect(() => {
    const f = () => setOn(watched.has(c.id));
    listeners.add(f);
    f();
    return () => { listeners.delete(f); };
  }, [c.id]);
  useEffect(() => {
    let busy = false;
    const tick = async () => {
      if (busy) return;
      busy = true;
      try {
        const r = await invoke<{ applied: unknown[]; failed?: unknown[]; watching: number }>('documents.hangulSync',
          { params: { caseId: c.id }, body: { step }, idempotencyKey: newKey() });
        if (r.data.applied.length || r.data.failed?.length) {  // 반영하지 못한 것도 대화에 알림이 남는다
          await Promise.all([
            qc.invalidateQueries({ queryKey: ['case', c.id] }), qc.invalidateQueries({ queryKey: ['messages', c.id] }),
            qc.invalidateQueries({ queryKey: ['layout', c.id] }), qc.invalidateQueries({ queryKey: ['step', c.id] }),
          ]);
        }
        if (r.data.watching === 0) { watched.delete(c.id); setOn(false); } else if (!on) { watched.add(c.id); setOn(true); }
      } catch { /* 다음 확인 때 다시 */ } finally { busy = false; }
    };
    if (!on) { void tick(); return undefined; }  // 사건을 열 때 한 번: 잠긴 동안·프로그램을 끈 동안 한글에서 저장한 사본이 있는지(2026-12-17)
    const t = window.setInterval(tick, SYNC_MS);
    return () => window.clearInterval(t);
  }, [on, c.id, step, qc]);
}
