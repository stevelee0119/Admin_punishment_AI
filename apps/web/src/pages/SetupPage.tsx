import { useState } from 'react';
import { PeopleFields, peopleChanges, type People } from '../components/settings/PeopleFields';
import { Link, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, invoke } from '../lib/api';
import { useAuthStatus } from '../lib/auth';
import { Warn } from '../components/icons';
import { Chip, ErrorBanner } from '../components/ui';
import { QuestionsFields, emptyQA, questionsBody, questionsProblem, type QA } from '../components/settings/QuestionsFields';

/** build_id('skt/A.X-4.0-Light@…:Q4_K_M …')에서 화면용 모델 이름만 뽑는다. */
function aiModelName(id?: string) {
  const repo = (id ?? '').split('@')[0].split('/').pop() ?? '';
  return repo.replace(/-/g, ' ').replace(/^A\.X /, 'A.X ') || 'AI 모델';
}

const STEPS = ['비밀번호·본인 확인', '부대 기본정보', '환경 확인', '설정 완료'];

/** /setup 최초 설정 (시안 F, PRD §12.1). 복구키 대신 본인 확인 질문 3개(2026-12-05 사용자 결정). */
export function SetupPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const auth = useAuthStatus();
  const [step, setStep] = useState(auth.data?.setup_done ? 2 : 1);
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [qa, setQa] = useState<QA[]>(emptyQA);
  const [unit, setUnit] = useState('');
  const [people, setPeople] = useState<People>({});
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function doSetup() {
    setErr(null);
    if (pw !== pw2) return setErr(new ApiError(422, 'PASSWORD_MISMATCH', '두 비밀번호가 다릅니다.'));
    const problem = questionsProblem(qa);
    if (problem) return setErr(new ApiError(422, 'QUESTIONS_INVALID', problem));
    setBusy(true);
    try {
      await invoke('auth.setup', { body: { password: pw, questions: questionsBody(qa) } });
      setPw('');
      setPw2('');
      setQa(emptyQA());
      setStep(2);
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
  const aiReady = !!ai?.available && ai.kind !== 'mock';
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
        <header className="hd"><h1>{['공용 비밀번호와 본인 확인 질문', '부대 기본정보', '환경 확인', '설정 완료'][step - 1]}</h1></header>
        {err ? <ErrorBanner error={err} /> : null}
        {step === 1 && (
          <form className="g2" onSubmit={(e) => { e.preventDefault(); doSetup(); }}>
            <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div className="f"><label htmlFor="pw">공용 비밀번호</label>
                <input id="pw" className="inp" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="12자 이상, 띄어쓰기 포함 문구 가능" /></div>
              <div className="f"><label htmlFor="pw2">비밀번호 확인</label>
                <input id="pw2" className="inp" type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} placeholder="한 번 더 입력" /></div>
              <p className="nt">담당자가 바뀌어도 같은 비밀번호와 자료를 이어서 사용합니다.</p>
              <p className="nt w-t" style={{ display: 'flex', gap: 6 }}><Warn /> 비밀번호를 잊으면 오른쪽 질문에 답해 다시 정할 수 있어요. 허가된 담당자만 아는 내용으로 정하세요.</p>
              <button className="btn pri" type="submit" disabled={busy || pw.length < 12}>다음: 부대 기본정보</button>
              <p className="nt">다른 PC에서 쓰던 자료가 있나요? <Link to="/recover">백업 파일로 시작하기</Link></p>
            </div>
            <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <b>본인 확인 질문</b>
              <p className="nt">비밀번호를 잊었을 때 세 질문에 모두 맞게 답하면 비밀번호를 다시 정할 수 있어요.
                답은 저장하지 않고 자료를 여는 열쇠를 만드는 데만 써요. 남이 짐작하기 어려운 답일수록 안전해요.</p>
              <QuestionsFields value={qa} onChange={setQa} />
            </div>
          </form>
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
          <div className="card" style={{ maxWidth: 640, display: 'flex', flexDirection: 'column', gap: 10 }}>
            <table className="tbl" style={{ tableLayout: 'fixed', width: '100%' }}><tbody>
              <tr><td style={{ width: 110 }}>AI 연결</td><td style={{ overflowWrap: 'anywhere' }}>
                <Chip tone={aiReady ? 'ok' : 'w'}>{aiReady ? '연결됨' : ai?.kind === 'mock' ? '개발용 Mock(실제 AI 아님)' : '연결되지 않음'}</Chip>
                {aiReady && <div className="nt" style={{ marginTop: 4 }}>모델: {aiModelName(ai?.build_id)}</div>}
                {!aiReady && ai?.reason && <div className="nt" style={{ marginTop: 4 }}>사유: {ai.reason}</div>}
              </td></tr>
            </tbody></table>
            {aiReady ? (
              <p className="nt">AI 모델이 연결되어 대화 정리·규정 질문의 답 문장 강조·AI 설명을 모두 사용할 수 있어요.</p>
            ) : (
              <div>
                <b>AI가 연결되지 않으면 이렇게 달라져요</b>
                <ul className="nt" style={{ margin: '6px 0 0', paddingLeft: 18, lineHeight: 1.7 }}>
                  <li>대화 답은 규칙으로만 정리해요. 규칙이 찾지 못한 내용은 다시 묻거나 직접 입력해 주셔야 해요.</li>
                  <li>질문인지 답인지 애매한 말은 사건 정보를 바꾸지 않고 ‘질문인가요, 답인가요?’로 되물어요.</li>
                  <li>규정 질문에는 관련 조문 원문만 보여 주고, 답이 되는 문장 강조와 ‘AI 설명’은 나오지 않아요.</li>
                  <li>5~10단계에서 질문과 다른 칸의 내용을 말하면 알맞은 칸을 골라 넣지 못하고 다시 물어요.</li>
                </ul>
                <p className="nt" style={{ marginTop: 6 }}>혐의사실 문장 만들기, 서식 초안·HWPX 저장, 근거 검색, 암호화 저장·백업은 AI 없이도 그대로 쓸 수 있어요.
                  AI를 쓰려면 AI 모델 묶음(models 아래 ax4 폴더)을 설치한 뒤 프로그램을 다시 켜 주세요.</p>
              </div>
            )}
            <div><button className="btn pri" onClick={() => setStep(4)}>다음</button></div>
          </div>
        )}
        {step === 4 && (
          <div className="card" style={{ maxWidth: 560 }}>
            <b>설정을 마쳤습니다.</b>
            <p className="nt">설정 화면에서 비밀번호·본인 확인 질문 변경과 백업을 관리할 수 있습니다.</p>
            <button className="btn pri" style={{ marginTop: 8 }} onClick={async () => { await qc.invalidateQueries({ queryKey: ['auth'] }); nav('/home'); }}>시작 안내로 이동</button>
          </div>
        )}
      </main>
    </div>
  );
}
