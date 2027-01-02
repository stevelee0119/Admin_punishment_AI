import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, invoke } from '../lib/api';
import { useAuthStatus } from '../lib/auth';
import { LockIcon, Warn } from '../components/icons';
import { LegalOfficer, SymbolArt } from '../components/illustrations';
import { ANSWER_INPUT } from '../components/settings/QuestionsFields';

const msg = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

/** /unlock 로그인 (2026-12-03 시안 C). 실패해도 자료를 파기하거나 영구 잠그지 않는다.
 * 비밀번호를 잊으면 본인 확인 질문에 답하고(2026-12-05 사용자 결정), 맞으면 새 비밀번호 설정 팝업을 띄운다.
 * 예전 저장소(복구키만 있는 경우)는 복구키 재설정을 계속 보인다. */
export function UnlockPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const method = useAuthStatus().data?.recovery_method;
  const [mode, setMode] = useState<'pw' | 'qa' | 'rk'>('pw');
  const [pw, setPw] = useState('');
  const [rk, setRk] = useState('');
  const [newPw, setNewPw] = useState('');
  const [newPw2, setNewPw2] = useState('');
  const [questions, setQuestions] = useState<string[]>([]);
  const [answers, setAnswers] = useState<string[]>(['', '', '']);
  const [resetToken, setResetToken] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const goHome = async () => { await qc.invalidateQueries({ queryKey: ['auth'] }); nav('/home', { replace: true }); };

  async function unlock() {
    setBusy(true);
    setErr(null);
    try {
      await invoke('auth.unlock', { body: { password: pw } });
      setPw('');
      await goHome();
    } catch (e) {
      setErr(msg(e, '로그인에 실패했습니다.'));
    } finally { setBusy(false); }
  }

  async function openQuestions() {
    setErr(null);
    try {
      const r = await invoke<{ questions: string[] }>('auth.recoverQuestions');
      setQuestions(r.data.questions);
      setAnswers(r.data.questions.map(() => ''));
      setMode('qa');
    } catch (e) { setErr(msg(e, '본인 확인 질문을 불러오지 못했습니다.')); }
  }

  async function verify() {
    setBusy(true);
    setErr(null);
    try {
      const r = await invoke<{ reset_token: string }>('auth.recoverVerify', { body: { answers } });
      setAnswers(answers.map(() => ''));
      setResetToken(r.data.reset_token);
    } catch (e) {
      const left = e instanceof ApiError ? (e.details?.attempts_left as number | undefined) : undefined;
      setErr(msg(e, '확인에 실패했습니다.') + (left && left > 0 ? ` (남은 기회 ${left}번)` : ''));
    } finally { setBusy(false); }
  }

  async function reset() {
    setBusy(true);
    setErr(null);
    try {
      await invoke('auth.recoverReset', { body: { reset_token: resetToken, new_password: newPw } });
      setNewPw('');
      setNewPw2('');
      setResetToken(null);
      await goHome();
    } catch (e) {
      if (e instanceof ApiError && e.code === 'RESET_TOKEN_EXPIRED') { setResetToken(null); setMode('qa'); }
      setErr(msg(e, '비밀번호를 정하지 못했습니다.'));
    } finally { setBusy(false); }
  }

  async function recover() {
    setBusy(true);
    setErr(null);
    try {
      await invoke('auth.recover', { body: { recovery_key: rk, new_password: newPw } });
      setRk('');
      setNewPw('');
      await goHome();
    } catch (e) {
      setErr(msg(e, '재설정에 실패했습니다.'));
    } finally { setBusy(false); }
  }

  const back = (
    <div className="login-foot"><span /><button className="btn plain sm" type="button" onClick={() => { setMode('pw'); setErr(null); }}>비밀번호로 로그인</button></div>
  );
  const errLine = err && <p id="pw-err" className="nt e-t" role="alert" style={{ display: 'flex', gap: 6 }}><Warn /> {err}</p>;

  // 로그인 화면(2026-12-03 사용자 선택 시안 C): 왼쪽 청람 카드(날짜·인사·법무관), 오른쪽 로그인·복구키 재설정
  return (
    <div className="app login-bg">
      <main className="login-wrap">
        <div className="login-card">
          <section className="login-hero" aria-hidden="true">
            <div className="login-brand"><SymbolArt width={190} className="login-symbol" />징계업무보조 AI</div>
            <p className="login-date">군기강 확립과 장병 인권보호를 위해</p>
            <h2 className="login-title">따뜻하게, 정확하게</h2>
            <p className="login-sub">대화하듯 말씀하시면<br />절차별 문서 초안을 만들어드려요</p>
            <div className="login-officer"><LegalOfficer size={190} /></div>
          </section>
          <section className="login-form">
          {mode === 'pw' ? (
            <form onSubmit={(e) => { e.preventDefault(); unlock(); }}>
              <h1>로그인</h1>
              <p className="nt">공용 비밀번호를 입력해 주세요.</p>
              <div className="f"><label htmlFor="pw">공용 비밀번호</label>
                <input id="pw" className={'inp' + (err ? ' er' : '')} type="password" autoFocus autoComplete="current-password"
                  value={pw} onChange={(e) => setPw(e.target.value)} aria-invalid={!!err} aria-describedby={err ? 'pw-err' : undefined} /></div>
              {errLine}
              <button className="btn pri lg" type="submit" disabled={busy || !pw}>로그인</button>
              <div className="login-foot">
                <span className="nt login-safe"><LockIcon /> 이 PC에만 암호화 저장</span>
                {method === 'questions' ? <button className="btn plain sm" type="button" onClick={openQuestions}>비밀번호를 잊으셨나요?</button>
                  : method === 'recovery_key' ? <button className="btn plain sm" type="button" onClick={() => { setMode('rk'); setErr(null); }}>복구키로 재설정</button>
                  : null}
              </div>
            </form>
          ) : mode === 'qa' ? (
            <form onSubmit={(e) => { e.preventDefault(); verify(); }}>
              <h1>본인 확인</h1>
              <p className="nt">처음 설정할 때 정한 질문에 답해 주세요. 세 답이 모두 맞으면 새 비밀번호를 정할 수 있어요. 띄어쓰기·대소문자는 구분하지 않아요.</p>
              {questions.map((q, i) => (
                <div className="f" key={i}><label htmlFor={`qa${i}`}>{q}</label>
                  <input id={`qa${i}`} className="inp" {...ANSWER_INPUT} autoFocus={i === 0} value={answers[i] ?? ''}
                    onChange={(e) => setAnswers(answers.map((a, j) => (j === i ? e.target.value : a)))} /></div>
              ))}
              {errLine}
              <button className="btn pri lg" type="submit" disabled={busy || answers.some((a) => !a.trim())}>확인</button>
              {back}
            </form>
          ) : (
            <form onSubmit={(e) => { e.preventDefault(); recover(); }}>
              <h1>복구키로 재설정</h1>
              <p className="nt">예전 판에서 처음 설정할 때 받은 복구키와 새 비밀번호를 입력해 주세요. 로그인한 뒤 설정에서 본인 확인 질문을 등록해 주세요.</p>
              <div className="f"><label htmlFor="rk">복구키</label>
                <input id="rk" className="inp" value={rk} onChange={(e) => setRk(e.target.value)} autoComplete="off" /></div>
              <div className="f"><label htmlFor="npw">새 비밀번호 (12자 이상)</label>
                <input id="npw" className="inp" type="password" value={newPw} onChange={(e) => setNewPw(e.target.value)} autoComplete="new-password" /></div>
              {errLine}
              <button className="btn pri lg" type="submit" disabled={busy || !rk || newPw.length < 12}>재설정</button>
              {back}
            </form>
          )}
          </section>
        </div>
      </main>
      {resetToken && (
        <div className="ov" role="presentation">
          <form className="dlg" role="dialog" aria-modal="true" aria-labelledby="reset-title" style={{ width: 'min(440px, 100%)', display: 'flex', flexDirection: 'column', gap: 12 }}
            onSubmit={(e) => { e.preventDefault(); reset(); }}>
            <h2 id="reset-title" style={{ margin: 0 }}>새 비밀번호 정하기</h2>
            <p className="nt" style={{ margin: 0 }}>본인 확인이 끝났어요. 새 공용 비밀번호를 정하면 바로 로그인돼요. 10분 안에 정해 주세요.
              이전 백업은 백업 당시 비밀번호나 당시 본인 확인 답으로 복원해요.</p>
            <div className="f"><label htmlFor="rpw">새 비밀번호 (12자 이상)</label>
              <input id="rpw" className="inp" type="password" autoFocus autoComplete="new-password" value={newPw} onChange={(e) => setNewPw(e.target.value)} /></div>
            <div className="f"><label htmlFor="rpw2">새 비밀번호 확인</label>
              <input id="rpw2" className="inp" type="password" autoComplete="new-password" value={newPw2} onChange={(e) => setNewPw2(e.target.value)} /></div>
            {newPw2 && newPw !== newPw2 && <p className="nt e-t" style={{ margin: 0 }}>두 비밀번호가 다릅니다.</p>}
            {err && <p className="nt e-t" role="alert" style={{ margin: 0 }}>{err}</p>}
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <button className="btn" type="button" onClick={() => { setResetToken(null); setNewPw(''); setNewPw2(''); setMode('pw'); }}>취소</button>
              <button className="btn pri" type="submit" disabled={busy || newPw.length < 12 || newPw !== newPw2}>비밀번호 정하고 로그인</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
