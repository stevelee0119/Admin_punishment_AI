import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, invoke } from '../lib/api';
import { LockIcon, Warn } from '../components/icons';
import { LegalOfficer, LogoMark } from '../components/illustrations';

/** /unlock 로그인 (2026-12-03 시안 C). 실패해도 자료를 파기하거나 영구 잠그지 않는다. */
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
      setErr(e instanceof ApiError ? e.message : '로그인에 실패했습니다.');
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

  const today = new Date().toLocaleDateString('ko-KR', { year: 'numeric', month: 'long', day: 'numeric', weekday: 'long' });
  // 로그인 화면(2026-12-03 사용자 선택 시안 C): 왼쪽 청람 카드(날짜·인사·법무관), 오른쪽 로그인·복구키 재설정
  return (
    <div className="app login-bg">
      <main className="login-wrap">
        <div className="login-card">
          <section className="login-hero" aria-hidden="true">
            <div className="login-brand"><LogoMark size={30} />징계업무보조 AI</div>
            <p className="login-date">{today}</p>
            <h2 className="login-title">한 건 한 건,<br />정확하고 따뜻하게</h2>
            <p className="login-sub">대화로 말씀하시면 별지 서식 초안을<br />함께 채워 드려요.</p>
            <div className="login-officer"><LegalOfficer size={190} /></div>
          </section>
          <section className="login-form">
          {newRk ? (
            <>
              <h1>새 복구키</h1>
              <p className="nt">비밀번호를 바꾸었습니다. 이전 복구키는 더 이상 쓸 수 없습니다. 새 복구키를 따로 보관하세요. 이전 백업은 당시 비밀번호·복구키로 복원합니다.</p>
              <code className="login-rk">{newRk}</code>
              <button className="btn pri lg" onClick={async () => { await qc.invalidateQueries({ queryKey: ['auth'] }); nav('/home', { replace: true }); }}>보관했습니다</button>
            </>
          ) : mode === 'pw' ? (
            <form onSubmit={(e) => { e.preventDefault(); unlock(); }}>
              <h1>로그인</h1>
              <p className="nt">공용 비밀번호를 입력해 주세요.</p>
              <div className="f"><label htmlFor="pw">공용 비밀번호</label>
                <input id="pw" className={'inp' + (err ? ' er' : '')} type="password" autoFocus autoComplete="current-password"
                  value={pw} onChange={(e) => setPw(e.target.value)} aria-invalid={!!err} aria-describedby={err ? 'pw-err' : undefined} /></div>
              {err && <p id="pw-err" className="nt e-t" style={{ display: 'flex', gap: 6 }}><Warn /> {err}</p>}
              <button className="btn pri lg" type="submit" disabled={busy || !pw}>로그인</button>
              <div className="login-foot">
                <span className="nt login-safe"><LockIcon /> 오프라인·암호화 저장</span>
                <button className="btn plain sm" type="button" onClick={() => { setMode('rk'); setErr(null); }}>복구키로 재설정</button>
              </div>
            </form>
          ) : (
            <form onSubmit={(e) => { e.preventDefault(); recover(); }}>
              <h1>복구키로 재설정</h1>
              <p className="nt">처음 설정할 때 받은 복구키와 새 비밀번호를 입력해 주세요.</p>
              <div className="f"><label htmlFor="rk">복구키</label>
                <input id="rk" className="inp" value={rk} onChange={(e) => setRk(e.target.value)} autoComplete="off" /></div>
              <div className="f"><label htmlFor="npw">새 비밀번호 (12자 이상)</label>
                <input id="npw" className="inp" type="password" value={newPw} onChange={(e) => setNewPw(e.target.value)} autoComplete="new-password" /></div>
              {err && <p className="nt e-t" style={{ display: 'flex', gap: 6 }}><Warn /> {err}</p>}
              <button className="btn pri lg" type="submit" disabled={busy || !rk || newPw.length < 12}>재설정</button>
              <div className="login-foot"><span /><button className="btn plain sm" type="button" onClick={() => { setMode('pw'); setErr(null); }}>비밀번호로 로그인</button></div>
            </form>
          )}
          </section>
        </div>
      </main>
    </div>
  );
}
