import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useMatch, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../lib/api';
import { useUi } from '../lib/store';
import type { AuthStatus } from '../lib/auth';
import type { Case } from '../lib/types';
import { BookIcon, CaseIcon, ClockIcon, GearIcon, HelpIcon, ListIcon, LockIcon, PanelIcon, Plus, SearchIcon } from './icons';
import { CommandPalette } from './CommandPalette';
import { LogoMark, OutpostScene } from './illustrations';
import { appVersion } from '../lib/version';
import { ErrorBoundary } from './ErrorBoundary';
import { AiNotice } from './AiNotice';
import { LawNotice } from './LawNotice';
import { ErrorBanner } from './ui';
import { UpdateNotice } from './UpdateNotice';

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

type BackupHealth = { failed_at: string | null; export_due: boolean };

/** 30분 자동 백업(2026-12-04 사용자 결정): 잠금 해제된 동안 몇 분마다 백엔드에 묻는다. 백엔드가 잠금 해제(또는 마지막 자동 백업) 뒤
 * 30분이 지났고 바뀐 내용이 있을 때만 백업하고 이전 백업을 정리한다. 이 확인은 자동 잠금 시간을 늘리지 않는다. 실패하면 화면 위에 알리되 사용은 막지 않는다. */
function useAutoBackup() {
  const qc = useQueryClient();
  useEffect(() => {
    const tick = async () => {
      try {
        const r = (await invoke<{ ok: boolean; backup_id?: string }>('backups.auto', { body: {} })).data;
        if (r?.backup_id || !r?.ok) qc.invalidateQueries({ queryKey: ['settings'] });
      } catch { /* 잠김·서비스 재시작 중: 다음 확인 때 다시 */ }
    };
    const t = window.setInterval(tick, 5 * 60_000);
    return () => window.clearInterval(t);
  }, [qc]);
}

/** 쓰다가 저장소 일부가 깨진 것을 알았을 때(2027-01-02). 백업은 만들 수 없으므로 백업 알림 대신 보인다. */
function DamageNotice() {
  return (
    <div className="banner e" role="alert">
      <span style={{ flex: 1 }}>사건 자료 일부가 깨졌어요. 읽히는 사건의 문서를 먼저 저장하고, 백업에서 복원해 주세요.</span>
      <Link className="btn sm" to="/recover">복원하기</Link>
    </div>
  );
}

/** 백업 알림(2026-12-17): 실패는 고칠 때까지, 외부 보관 권유(30일)는 '나중에'를 누르면 다음에 잠금을 풀 때까지 숨긴다. */
export function BackupNotice() {
  const q = useQuery({ queryKey: ['settings', 'backup'], queryFn: async () => (await invoke<BackupHealth>('backups.status', {})).data });
  const [later, setLater] = useState(false);
  const failed = q.data?.failed_at;
  if (!failed && (later || !q.data?.export_due)) return null;
  return (
    <div className={'banner ' + (failed ? 'e' : 'w')} role={failed ? 'alert' : 'status'}>
      <span style={{ flex: 1 }}>{failed
        ? `백업하지 못했어요(${new Date(failed).toLocaleString('ko-KR', { hour12: false })}). 입력한 내용은 저장되어 있어요. 디스크에 빈 공간이 있는지 확인해 주세요.`
        : '30일 넘게 백업을 다른 저장장치에 보관하지 않았어요. 이 PC가 고장 나면 자료를 되살릴 수 없어요.'}</span>
      <Link className="btn sm" to="/settings?sec=자료·백업">{failed ? '다시 백업하기' : '내보내기'}</Link>
      {!failed && <button type="button" className="btn sm" onClick={() => setLater(true)}>나중에</button>}
    </div>
  );
}

export function AppShell({ auth }: { auth: AuthStatus }) {
  useIdleLock(auth.auto_lock_minutes);
  useAutoBackup();
  const create = useCreateCase();
  const nav = useNavigate();
  const qc = useQueryClient();
  const loc = useLocation();
  const inCase = useMatch('/cases/:caseId/steps/:step');
  const lastCaseId = useUi((s) => s.lastCaseId);
  const lastStep = useUi((s) => s.lastStep);
  const collapsed = useUi((s) => s.sidebarCollapsed);
  const setSidebar = useUi((s) => s.setSidebar);
  const setPalette = useUi((s) => s.setPalette);
  const [err, setErr] = useState<unknown>(null);
  const caseLink = inCase ? inCase.pathname : lastCaseId ? `/cases/${lastCaseId}/steps/${lastStep}` : null;  // 마지막으로 본 단계로(2026-12-12)
  const newCase = () => create.mutate(undefined, { onError: setErr });
  const lock = async () => { try { await invoke('auth.lock', { body: {} }); } finally { qc.clear(); nav('/unlock', { replace: true }); } };

  // 메뉴는 하는 일별로 묶는다(업무 / 자료 / 환경)
  const groups = [
    { name: '업무', items: [{ to: '/cases', label: '사건 목록', icon: <ListIcon /> }, { to: '/reminders', label: '기한·확인사항', icon: <ClockIcon /> }] },
    { name: '자료', items: [{ to: '/knowledge', label: '법령·서식', icon: <BookIcon /> }] },
    { name: '환경', items: [{ to: '/settings', label: '설정', icon: <GearIcon /> }, { to: '/help', label: '도움말', icon: <HelpIcon /> }] },
  ];

  return (
    <div className={'app' + (collapsed ? ' sb-collapsed' : '')}>
      <nav className="sb" aria-label="주 메뉴">
        <div className="sb-top">
          <span className="sb-brand"><LogoMark /><h1>징계업무 보조 AI</h1></span>
          <button type="button" className="sb-toggle" aria-label={collapsed ? '메뉴 펼치기' : '메뉴 접기'} title={collapsed ? '메뉴 펼치기' : '메뉴 접기'}
            aria-expanded={!collapsed} onClick={() => setSidebar(!collapsed)}><PanelIcon /></button>
        </div>
        <button type="button" className="nb search" aria-label="검색·이동 (Ctrl+K)" title="검색·이동 (Ctrl+K)" onClick={() => setPalette(true)}>
          <SearchIcon /><span className="lbl">검색·이동</span><kbd className="lbl">Ctrl K</kbd>
        </button>
        <button type="button" className="nb new" aria-label="새 사건 시작" title="새 사건 시작" disabled={create.isPending} onClick={newCase}>
          <Plus /><span className="lbl">새 사건 시작</span>
        </button>
        {groups.map((g) => (
          <div key={g.name} className="sb-group" role="group" aria-label={g.name}>
            <div className="sb-gname lbl">{g.name}</div>
            {g.name === '업무' && caseLink && (
              <NavLink to={caseLink} className={() => 'nb' + (inCase ? ' cur' : '')} aria-label="현재 사건" title="현재 사건">
                <CaseIcon /><span className="lbl">현재 사건</span>
              </NavLink>
            )}
            {g.items.map((it) => (
              <NavLink key={it.to} to={it.to} className="nb" aria-label={it.label} title={it.label} end>
                {it.icon}<span className="lbl">{it.label}</span>
              </NavLink>
            ))}
          </div>
        ))}
        <OutpostScene />
        <div className="foot">
          <button type="button" className="nb" aria-label="잠금" title="잠금" onClick={lock}><LockIcon /><span className="lbl">잠금</span></button>
          <div className="sb-status lbl"><span className="live" aria-hidden="true" />이 PC에만 암호화 저장<br />{auth.auto_lock_minutes}분 동안 쓰지 않으면 잠금
            {auth.profile === 'development' && <span className="dev">개발 프로필</span>}</div>
          <div className="sb-ver lbl" aria-label="프로그램 버전">{appVersion()}</div>
        </div>
      </nav>
      {err ? <div style={{ position: 'absolute', left: 220, top: 8, zIndex: 60 }}><ErrorBanner error={err} /></div> : null}
      <div className="app-main">
        {auth.vault?.state === 'damaged' ? <DamageNotice /> : <BackupNotice />}
        <UpdateNotice />
        <LawNotice />
        <AiNotice />
        <div className="app-page"><ErrorBoundary resetKey={loc.pathname}><Outlet /></ErrorBoundary></div>
      </div>
      <CommandPalette onNewCase={newCase} onLock={lock} />
    </div>
  );
}
