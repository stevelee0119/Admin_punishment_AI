import { useState } from 'react';
import { PeopleFields, peopleChanges, type People } from '../components/settings/PeopleFields';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, invoke } from '../lib/api';
import { useAuthStatus } from '../App';
import { Warn } from '../components/icons';
import { Chip, ErrorBanner } from '../components/ui';

const STEPS = ['비밀번호·복구키', '부대 기본정보', '환경 확인', '설정 완료'];

/** /setup 최초 설정 (시안 F, PRD §12.1). 복구키는 한 번만 표시한다. */
export function SetupPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const auth = useAuthStatus();
  const [step, setStep] = useState(auth.data?.setup_done ? 2 : 1);
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [rk, setRk] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [unit, setUnit] = useState('');
  const [people, setPeople] = useState<People>({});
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function doSetup() {
    setErr(null);
    if (pw !== pw2) return setErr(new ApiError(422, 'PASSWORD_MISMATCH', '두 비밀번호가 다릅니다.'));
    setBusy(true);
    try {
      const r = await invoke<{ recovery_key: string }>('auth.setup', { body: { password: pw } });
      setRk(r.data.recovery_key);
      setPw('');
      setPw2('');
    } catch (e) { setErr(e); } finally { setBusy(false); }
  }

  async function saveUnit() {
    setErr(null);
    try {
      const values = { ...(unit.trim() ? { 'unit.name': unit.trim() } : {}), ...peopleChanges(people, {}, false) };
      if (Object.keys(values).length) await invoke('settings.patch', { body: { values } });
      setStep(3);
    } catch (e) { setErr(e); }
  }

  const ai = auth.data?.ai;
  return (
    <div className="app">
      <nav className="sb" aria-label="설정 단계">
        <h1>최초 설정</h1>
        <div className="sub">4단계 중 {step}단계</div>
        {STEPS.map((s, i) => (
          <div key={s} className={'nb' + (step === i + 1 ? ' cur' : '')} aria-current={step === i + 1 ? 'step' : undefined}>
            <span className="lbl">{i + 1} {s}</span>
          </div>
        ))}
      </nav>
      <main className="mn">
        <header className="hd"><h1>{['공용 비밀번호와 복구키', '부대 기본정보', '환경 확인', '설정 완료'][step - 1]}</h1></header>
        {err ? <ErrorBanner error={err} /> : null}
        {step === 1 && (
          <div className="g2">
            <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {!rk ? (
                <form onSubmit={(e) => { e.preventDefault(); doSetup(); }} style={{ display: 'contents' }}>
                  <div className="f"><label htmlFor="pw">공용 비밀번호</label>
                    <input id="pw" className="inp" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="12자 이상, 띄어쓰기 포함 문구 가능" /></div>
                  <div className="f"><label htmlFor="pw2">비밀번호 확인</label>
                    <input id="pw2" className="inp" type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} placeholder="한 번 더 입력" /></div>
                  <p className="nt">담당자가 바뀌어도 같은 비밀번호와 자료를 이어서 사용합니다.</p>
                  <button className="btn pri" type="submit" disabled={busy || pw.length < 12}>다음: 복구키 발급</button>
                </form>
              ) : (
                <>
                  <b>복구키</b>
                  <code style={{ fontSize: 16, letterSpacing: 1, wordBreak: 'break-all', background: 'var(--bg)', padding: 12, borderRadius: 10 }}>{rk}</code>
                  <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} /> 복구키를 오프라인으로 따로 적어 보관했습니다.
                  </label>
                  <button className="btn pri" disabled={!saved} onClick={() => { setRk(null); setStep(2); }}>다음: 부대 기본정보</button>
                </>
              )}
            </div>
            <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <b>복구키</b>
              <p className="nt w-t" style={{ display: 'flex', gap: 6 }}><Warn /> 복구키는 화면에 한 번 표시됩니다. 오프라인으로 따로 보관하세요. 분실하면 비밀번호를 잊었을 때 자료를 열 수 없습니다.</p>
              <p className="nt">비밀번호와 복구키 원문은 저장하지 않습니다. 둘 다 잃으면 암호화된 자료를 우회해 여는 기능은 없습니다.</p>
            </div>
          </div>
        )}
        {step === 2 && (
          <div className="card" style={{ maxWidth: 560, display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div className="f"><label htmlFor="unit">부대명 (선택)</label>
              <input id="unit" className="inp" value={unit} onChange={(e) => setUnit(e.target.value)} placeholder="예: 소속 부대명" /></div>
            <p className="nt">부대명에서 징계권자·수신처를 추정하지 않습니다. 수신처는 검토된 부대 매핑이 준비되면 확인 후 사용합니다.</p>
            <PeopleFields values={people} onChange={setPeople} />
            <div><button className="btn pri" onClick={saveUnit}>다음: 환경 확인</button></div>
          </div>
        )}
        {step === 3 && (
          <div className="card" style={{ maxWidth: 640 }}>
            <table className="tbl"><tbody>
              <tr><td>한컴 한글</td><td><Chip tone="w">실제 Windows PC에서 확인 필요</Chip></td></tr>
              <tr><td>AI 모델</td><td>{ai?.available
                ? <Chip tone={ai.kind === 'mock' ? 'w' : 'ok'}>{ai.kind === 'mock' ? '개발용 Mock (실제 AI 아님)' : '사용 가능 · ' + ai.build_id}</Chip>
                : <Chip tone="w">미확인 · 직접 입력은 사용 가능</Chip>}</td></tr>
              <tr><td>외부 통신</td><td><Chip tone="ok">사용하지 않음</Chip></td></tr>
            </tbody></table>
            <div style={{ marginTop: 10 }}><button className="btn pri" onClick={() => setStep(4)}>다음</button></div>
          </div>
        )}
        {step === 4 && (
          <div className="card" style={{ maxWidth: 560 }}>
            <b>설정을 마쳤습니다.</b>
            <p className="nt">설정 화면에서 비밀번호 변경·백업을 관리할 수 있습니다.</p>
            <button className="btn pri" style={{ marginTop: 8 }} onClick={async () => { await qc.invalidateQueries({ queryKey: ['auth'] }); nav('/home'); }}>시작 안내로 이동</button>
          </div>
        )}
      </main>
    </div>
  );
}
