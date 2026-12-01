import { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useMatch, useNavigate } from 'react-router-dom';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../lib/api';
import { useUi } from '../lib/store';
import type { AuthStatus } from '../App';
import type { Case } from '../lib/types';
import { BookIcon, CaseIcon, ClockIcon, GearIcon, HelpIcon, ListIcon, Plus } from './icons';
import { ErrorBanner } from './ui';

/** 신규 사건: 서버에서 임시 사건을 즉시 만든다. 재클릭 방지 + Idempotency-Key(PRD §3.1). */
export function useCreateCase() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const key = useRef(newKey());
  return useMutation({
    mutationFn: async () => (await invoke<Case>('cases.create', { body: {}, idempotencyKey: key.current })).data,
    onSuccess: (c) => {
      key.current = newKey();
      qc.invalidateQueries({ queryKey: ['cases'] });
      nav(`/cases/${c.id}/steps/1`);
    },
  });
}

function useIdleLock(minutes: number) {
  const nav = useNavigate();
  const qc = useQueryClient();
  useEffect(() => {
    let t: number | undefined;
    const reset = () => {
      window.clearTimeout(t);
      t = window.setTimeout(async () => {
        try { await invoke('auth.lock', { body: {} }); } finally { qc.clear(); nav('/unlock', { replace: true }); }
      }, minutes * 60_000);
    };
    const evs = ['keydown', 'pointerdown', 'wheel'] as const;
    evs.forEach((e) => window.addEventListener(e, reset, { passive: true }));
    reset();
    return () => { window.clearTimeout(t); evs.forEach((e) => window.removeEventListener(e, reset)); };
  }, [minutes, nav, qc]);
}

export function AppShell({ auth }: { auth: AuthStatus }) {
  useIdleLock(auth.auto_lock_minutes);
  const create = useCreateCase();
  const inCase = useMatch('/cases/:caseId/steps/:step');
  const lastCaseId = useUi((s) => s.lastCaseId);
  const [err, setErr] = useState<unknown>(null);
  const caseLink = inCase ? inCase.pathname : lastCaseId ? `/cases/${lastCaseId}/steps/1` : null;

  const items = [
    { to: '/cases', label: '사건 목록', icon: <ListIcon /> },
    { to: '/reminders', label: '기한·확인사항', icon: <ClockIcon /> },
    { to: '/knowledge', label: '법령·서식', icon: <BookIcon /> },
    { to: '/settings', label: '설정', icon: <GearIcon /> },
    { to: '/help', label: '도움말', icon: <HelpIcon /> },
  ];

  return (
    <div className="app">
      <nav className="sb" aria-label="주 메뉴">
        <h1>징계업무 보조 AI</h1>
        <div className="sub">사건정보 정리와 문서 초안</div>
        <button
          type="button"
          className="nb new"
          aria-label="새 사건 시작"
          title="새 사건 시작"
          disabled={create.isPending}
          onClick={() => create.mutate(undefined, { onError: setErr })}
        >
          <Plus /><span className="lbl">새 사건 시작</span>
        </button>
        {caseLink && (
          <NavLink to={caseLink} className={() => 'nb' + (inCase ? ' cur' : '')} aria-label="현재 사건" title="현재 사건">
            <CaseIcon /><span className="lbl">현재 사건</span>
          </NavLink>
        )}
        {items.map((it) => (
          <NavLink key={it.to} to={it.to} className="nb" aria-label={it.label} title={it.label} end>
            {it.icon}<span className="lbl">{it.label}</span>
          </NavLink>
        ))}
        <div className="foot">
          오프라인 · 암호화 저장<br />{auth.auto_lock_minutes}분 후 자동 잠금
          {auth.profile === 'development' && <><br /><span style={{ color: 'var(--warn)', fontWeight: 600 }}>개발 프로필</span></>}
        </div>
      </nav>
      {err ? <div style={{ position: 'absolute', left: 220, top: 8, zIndex: 60 }}><ErrorBanner error={err} /></div> : null}
      <Outlet />
    </div>
  );
}
