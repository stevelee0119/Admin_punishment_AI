import { useState } from 'react';
import { useMutation, useQuery, useQueryClient, type UseMutationResult } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { invoke } from '../../lib/api';
import { Check } from '../icons';
import { ErrorBanner } from '../ui';
import { KIND, type BackupRow } from './BackupCard';
import { ANSWER_INPUT } from './QuestionsFields';
import { IS_DESKTOP } from './shared';

type Source = { src: 'list' | 'file'; bid: string; devName: string };
type SourceSet = { setSrc: (s: 'list' | 'file') => void; setBid: (v: string) => void; setDevName: (v: string) => void; onChange: () => void };

/** 복원할 백업 고르기: 이 PC의 목록 또는 내보낸 파일. onChange는 앞의 검사 결과를 지운다. */
function SourcePicker({ backups, src, bid, devName, setSrc, setBid, setDevName, onChange }: { backups: BackupRow[] } & Source & SourceSet) {
  return (
    <>
      <div style={{ display: 'flex', gap: 6 }} role="radiogroup" aria-label="복원할 백업">
        <button type="button" role="radio" aria-checked={src === 'list'} disabled={!backups.length} className={'btn sm' + (src === 'list' ? ' pri' : '')}
          onClick={() => { setSrc('list'); onChange(); }}>이 PC의 백업</button>
        <button type="button" role="radio" aria-checked={src === 'file'} className={'btn sm' + (src === 'file' ? ' pri' : '')}
          onClick={() => { setSrc('file'); onChange(); }}>내보낸 백업 파일</button>
      </div>
      {src === 'list' ? (
        <div className="f" style={{ marginTop: 6 }}><label htmlFor="rs-file">이 PC의 백업</label>
          <select id="rs-file" className="inp" value={bid} onChange={(e) => { setBid(e.target.value); onChange(); }}>
            {backups.map((b) => <option key={b.id} value={b.id}>{new Date(b.created_at).toLocaleString('ko-KR', { hour12: false })} · {KIND[b.kind] ?? b.kind}</option>)}
          </select></div>
      ) : IS_DESKTOP ? (
        <p className="nt" style={{ marginTop: 6 }}>아래에서 비밀번호를 넣고 <b>[백업 파일 선택·검사]</b>를 누르면 파일 선택 창이 열려요. USB 등에 내보내 둔 .dabk 파일을 고르세요.</p>
      ) : (
        <div className="f" style={{ marginTop: 6 }}><label htmlFor="rs-dev">백업 파일 이름(개발용 웹 화면: 데이터 폴더/backups에 둔 파일)</label>
          <input id="rs-dev" className="inp" value={devName} onChange={(e) => setDevName(e.target.value)} placeholder="예: backup-2026-12-04-xxxxxxxx.dabk" /></div>
      )}
    </>
  );
}

/** 백업 당시 본인 확인 질문의 답. */
function AnswerFields({ questions, changed, unknown, answers, setAnswers }: { questions: string[]; changed: boolean; unknown: boolean; answers: string[]; setAnswers: (v: string[]) => void }) {
  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 6, minWidth: 260 }}>
      {changed && <p className="nt w-t" style={{ margin: 0 }}>이 백업은 당시 질문이 지금과 달라요. 아래 당시 질문에 답해 주세요.</p>}
      {!questions.length && <p className="nt" style={{ margin: 0 }}>{unknown ? '[백업 파일 선택·검사]로 파일을 고르면 그 백업의 질문을 보여 드려요.'
        : '본인 확인 질문이 없어요. 백업 당시 비밀번호로 열어 주세요.'}</p>}
      {questions.map((q, i) => (
        <div className="f" key={q}><label htmlFor={`rs-a${i}`}>{q}</label>
          <input id={`rs-a${i}`} className="inp" {...ANSWER_INPUT} value={answers[i] ?? ''}
            onChange={(e) => setAnswers(answers.map((a, j) => (j === i ? e.target.value : a)))} /></div>
      ))}
    </div>
  );
}

/** 검사 결과와 '현재 자료 대체' 확인. */
function RestorePreview({ data, ack, setAck, commit }: { data: any; ack: boolean; setAck: (v: boolean) => void; commit: UseMutationResult<any, Error, void> }) {
  return (
    <div className="check-box" style={{ marginTop: 6 }}>
      <p style={{ margin: 0 }}><Check /> 검사 통과 · 만든 때 {new Date(data.created_at).toLocaleString('ko-KR', { hour12: false })} · 앱 {data.app_version} · 사건 {data.case_count}건 · 보관 파일 {data.blob_count}개</p>
      {data.notices.map((n: string) => <p key={n} className="nt" style={{ margin: 0 }}>· {n}</p>)}
      <label style={{ display: 'flex', gap: 6, marginTop: 6 }}><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />현재 자료를 이 백업으로 대체합니다.</label>
      {commit.error ? <ErrorBanner error={commit.error} /> : null}
      <button className="btn dg sm" style={{ marginTop: 6 }} disabled={!ack || commit.isPending} onClick={() => commit.mutate()}>현재 자료 대체</button>
    </div>
  );
}

/** 복원(2026-12-04 사용자 요청: 내보낸 파일 불러오기 메뉴를 분명히): 백업 고르기(이 PC 목록 또는 [백업 파일 선택]) → 당시 비밀번호/복구키로 검사
 * → 미리보기 → ‘현재 자료 대체’ 확인 → 안전 백업 후 교체 → 다시 잠금 해제.
 * before: 로그인 전 복구 화면(2027-01-02). 지금 질문을 알 수 없으므로 고른 백업의 질문을 쓴다. */
export function RestoreCard({ backups, before = false }: { backups: (BackupRow & { questions?: string[] })[]; before?: boolean }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [ack, setAck] = useState(false);
  const [src, setSrc] = useState<'list' | 'file'>(backups.length ? 'list' : 'file');
  const [bid, setBid] = useState(backups[0]?.id ?? '');
  const [devName, setDevName] = useState('');
  const [mode, setMode] = useState<'password' | 'answers' | 'recovery'>('password');
  const [secret, setSecret] = useState('');
  // 본인 확인 답: 처음엔 지금 질문을 보이고, 백업 당시 질문이 다르면 서버가 알려 준 당시 질문으로 바꾼다.
  const cur = useQuery({ queryKey: ['auth', 'questions'], enabled: !before,
    queryFn: async () => (await invoke<{ questions: string[] }>('auth.questions')).data });
  const [bkQuestions, setBkQuestions] = useState<string[] | null>(null);
  const picked = before && src === 'list' ? backups.find((b) => b.id === bid)?.questions : undefined;
  const questions = bkQuestions ?? picked ?? cur.data?.questions ?? [];
  const [answers, setAnswers] = useState<string[]>(['', '', '']);
  const inspect = useMutation({
    mutationFn: async () => (await invoke<any>('restores.inspect', { body: {
      ...(src === 'list' ? { backup_id: bid } : IS_DESKTOP ? {} : { file_name: devName.trim() }),
      ...(mode === 'answers' ? { answers } : { [mode === 'password' ? 'password' : 'recovery_key']: secret }) } })).data,
    onSettled: () => { setSecret(''); setAnswers(['', '', '']); },
    onError: (e) => {
      const qs = (e as any)?.details?.questions;
      if (Array.isArray(qs) && qs.length) setBkQuestions(qs);
    },
  });
  const commit = useMutation({
    mutationFn: async () => (await invoke<any>('restores.commit', { body: { inspect_token: inspect.data.inspect_token, replace_ack: true } })).data,
    onSuccess: () => { qc.clear(); nav('/unlock', { replace: true }); },
  });
  const askFirst = before && src === 'file' && !questions.length;  // 어느 파일인지 골라야 질문을 안다
  const hasSecret = mode === 'answers' ? askFirst || questions.length > 0 && answers.slice(0, questions.length).every((a) => a.trim()) : !!secret;
  const ready = hasSecret && (src === 'list' ? !!bid : IS_DESKTOP || !!devName.trim());
  return (
    <div className="card">
      <b>백업에서 복원</b>
      <p className="nt">이 PC의 백업이나, ‘내보내기’로 다른 곳에 저장해 둔 백업 파일(.dabk)을 불러와 복원해요. 다른 PC에서 만든 백업도 돼요.
        백업 당시 비밀번호나 당시 본인 확인 답(예전 백업은 당시 복구키)이 필요해요. {before ? '지금 있는 파일은 지우지 않고 30일 동안 옆에 둬요.'
          : '복원 전에 현재 자료를 자동으로 안전 백업하고, 실패하면 현재 자료로 되돌려요.'}</p>
      <SourcePicker backups={backups} src={src} bid={bid} devName={devName} setSrc={setSrc} setBid={setBid} setDevName={setDevName}
        onChange={() => { inspect.reset(); setBkQuestions(null); }} />
      <div style={{ display: 'flex', gap: 6, marginTop: 6 }} role="radiogroup" aria-label="해제 방법">
        <button type="button" role="radio" aria-checked={mode === 'password'} className={'btn sm' + (mode === 'password' ? ' pri' : '')} onClick={() => setMode('password')}>당시 비밀번호</button>
        <button type="button" role="radio" aria-checked={mode === 'answers'} className={'btn sm' + (mode === 'answers' ? ' pri' : '')} onClick={() => setMode('answers')}>당시 본인 확인 답</button>
        <button type="button" role="radio" aria-checked={mode === 'recovery'} className={'btn sm' + (mode === 'recovery' ? ' pri' : '')} onClick={() => setMode('recovery')}>당시 복구키(예전 백업)</button>
      </div>
      <form style={{ display: 'flex', gap: 8, alignItems: 'flex-end', marginTop: 6, flexWrap: 'wrap' }} onSubmit={(e) => { e.preventDefault(); inspect.mutate(); }}>
        {mode === 'answers' ? (
          <AnswerFields questions={questions} changed={!!bkQuestions && !before} unknown={before && src === 'file' && !questions.length} answers={answers} setAnswers={setAnswers} />
        ) : (
          <div className="f" style={{ flex: 1 }}><label htmlFor="rs-secret">{mode === 'password' ? '백업 당시 비밀번호' : '백업 당시 복구키'}</label>
            <input id="rs-secret" className="inp" type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} /></div>
        )}
        <button className="btn" type="submit" disabled={!ready || inspect.isPending}>{src === 'file' && IS_DESKTOP ? '백업 파일 선택·검사' : '검사'}</button>
      </form>
      {inspect.error && (inspect.error as any)?.code !== 'CANCELLED' ? <ErrorBanner error={inspect.error} /> : null}
      {inspect.data && <RestorePreview data={inspect.data} ack={ack} setAck={setAck} commit={commit} />}
    </div>
  );
}
