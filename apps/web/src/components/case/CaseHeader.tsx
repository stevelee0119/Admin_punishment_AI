import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import { useUi } from '../../lib/store';
import type { Case } from '../../lib/types';
import { Check } from '../icons';
import { Chip } from '../ui';

const LC: Record<string, string> = { active: '진행 중', waiting: '회신 대기', suspended: '중지', transferred: '이송', closed: '종결', archived: '보관' };

export function CaseHeader({ c, draftSavedAt, draftState, warnCount }: {
  c: Case; draftSavedAt: string | null; draftState: 'idle' | 'saving' | 'saved' | 'error'; warnCount: number;
}) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const setDrawer = useUi((s) => s.setDrawer);
  const time = draftSavedAt ? new Date(draftSavedAt).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false }) : null;
  return (
    <header className="hd">
      <h2>{c.title}</h2>
      <Chip>{LC[c.lifecycle] ?? c.lifecycle}</Chip>
      {draftState === 'error' ? <Chip tone="e">임시저장 실패 · 입력 유지</Chip>
        : draftState === 'saving' ? <Chip tone="w">임시저장 중…</Chip>
        : time ? <Chip tone="ok"><Check />임시저장 {time}</Chip> : null}
      {warnCount > 0 && <Chip tone="w">확인 필요 {warnCount}</Chip>}
      <span className="nt">내부번호 {c.internal_number}{c.official_number ? ` · 공식번호 ${c.official_number}` : ''}</span>
      <span className="sp" />
      <button className="btn sm drawer-btn" onClick={() => setDrawer(true)}>문서·점검</button>
      <button className="btn sm" onClick={async () => { await invoke('auth.lock', { body: {} }); qc.clear(); nav('/unlock', { replace: true }); }}>잠금</button>
    </header>
  );
}
