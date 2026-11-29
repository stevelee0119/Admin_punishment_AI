import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, invoke } from '../lib/api';
import { Warn } from '../components/icons';

/** /unlock 로그인 (시안 E). 실패해도 자료를 파기하거나 영구 잠그지 않는다. */
export function UnlockPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [mode, setMode] = useState<'pw' | 'rk'>('pw');
  const [pw, setPw] = useState('');
  const [rk, setRk] = useState('');
  const [newPw, setNewPw] = useState('');
  const [newRk, setNewRk] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function unlock() {
    setBusy(true);
    setErr(null);
    try {
      await invoke('auth.unlock', { body: { password: pw } });
      setPw('');
      await qc.invalidateQueries({ queryKey: ['auth'] });
      nav('/home', { replace: true });
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : '잠금 해제에 실패했습니다.');
    } finally { setBusy(false); }
  }

  async function recover() {
    setBusy(true);
    setErr(null);
    try {
      const r = await invoke<{ recovery_key: string }>('auth.recover', { body: { recovery_key: rk, new_password: newPw } });
      setNewRk(r.data.recovery_key);
      setRk('');
      setNewPw('');
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : '재설정에 실패했습니다.');
    } finally { setBusy(false); }
  }

  return (
    <div className="app" style={{ background: 'var(--sidebar)' }}>
      <main className="cc">
        <div className="card" style={{ width: 400, display: 'flex', flexDirection: 'column', gap: 12, padding: 24 }}>
          {newRk ? (
            <>
              <h1 style={{ margin: 0, fontSize: 20 }}>새 복구키</h1>
              <p className="nt">비밀번호를 바꾸었습니다. 이전 복구키는 더 이상 쓸 수 없습니다. 새 복구키를 따로 보관하세요. 이전 백업은 당시 비밀번호·복구키로 복원합니다.</p>
              <code style={{ wordBreak: 'break-all', background: 'var(--bg)', padding: 12, borderRadius: 10 }}>{newRk}</code>
              <button className="btn pri lg" onClick={async () => { await qc.invalidateQueries({ queryKey: ['auth'] }); nav('/home', { replace: true }); }}>보관했습니다</button>
            </>
          ) : mode === 'pw' ? (
            <form onSubmit={(e) => { e.preventDefault(); unlock(); }} style={{ display: 'contents' }}>
              <h1 style={{ margin: 0, fontSize: 20 }}>잠금 해제</h1>
              <p className="nt">공용 비밀번호를 입력해 주세요.</p>
              <div className="f"><label htmlFor="pw">비밀번호</label>
                <input id="pw" className={'inp' + (err ? ' er' : '')} type="password" autoFocus autoComplete="current-password"
                  value={pw} onChange={(e) => setPw(e.target.value)} aria-invalid={!!err} aria-describedby={err ? 'pw-err' : undefined} /></div>
              {err && <p id="pw-err" className="nt e-t" style={{ display: 'flex', gap: 6 }}><Warn /> {err}</p>}
              <button className="btn pri lg" type="submit" disabled={busy || !pw}>잠금 해제</button>
              <button className="btn plain" type="button" onClick={() => { setMode('rk'); setErr(null); }}>복구키로 비밀번호 재설정</button>
            </form>
          ) : (
            <form onSubmit={(e) => { e.preventDefault(); recover(); }} style={{ display: 'contents' }}>
              <h1 style={{ margin: 0, fontSize: 20 }}>복구키로 재설정</h1>
              <div className="f"><label htmlFor="rk">복구키</label>
                <input id="rk" className="inp" value={rk} onChange={(e) => setRk(e.target.value)} autoComplete="off" /></div>
              <div className="f"><label htmlFor="npw">새 비밀번호 (12자 이상)</label>
                <input id="npw" className="inp" type="password" value={newPw} onChange={(e) => setNewPw(e.target.value)} autoComplete="new-password" /></div>
              {err && <p className="nt e-t" style={{ display: 'flex', gap: 6 }}><Warn /> {err}</p>}
              <button className="btn pri lg" type="submit" disabled={busy || !rk || newPw.length < 12}>재설정</button>
              <button className="btn plain" type="button" onClick={() => { setMode('pw'); setErr(null); }}>비밀번호로 잠금 해제</button>
            </form>
          )}
        </div>
      </main>
    </div>
  );
}
