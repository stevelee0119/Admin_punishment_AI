import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, invoke } from '../../lib/api';
import { ErrorBanner } from '../ui';
import { QuestionsFields, emptyQA, questionsBody, questionsProblem, type QA } from './QuestionsFields';

/** 설정 › 비밀번호·본인 확인: 본인 확인 질문 보기·바꾸기(현재 비밀번호 필요). 예전 복구키는 질문을 등록하면 이 PC에서 더 쓰지 않는다. */
export function QuestionsCard() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['auth', 'questions'], queryFn: async () => (await invoke<{ questions: string[]; recovery_method: string }>('auth.questions')).data });
  const [qa, setQa] = useState<QA[]>(emptyQA);
  const [cur, setCur] = useState('');
  const [editing, setEditing] = useState(false);
  const save = useMutation({
    mutationFn: async () => {
      const problem = questionsProblem(qa);
      if (problem) throw new ApiError(422, 'QUESTIONS_INVALID', problem);
      return invoke('auth.setQuestions', { body: { current_password: cur, questions: questionsBody(qa) } });
    },
    onSuccess: () => { setCur(''); setQa(emptyQA()); setEditing(false); qc.invalidateQueries({ queryKey: ['auth'] }); },
  });
  const method = q.data?.recovery_method;
  return (
    <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 620 }}>
      <b>본인 확인 질문</b>
      {method === 'questions' ? (
        <>
          <p className="nt">비밀번호를 잊었을 때 아래 질문에 모두 맞게 답하면 새 비밀번호를 정할 수 있어요. 답은 저장하지 않아 여기서도 보이지 않아요.</p>
          <ol style={{ margin: 0, paddingLeft: 20 }}>{q.data!.questions.map((x) => <li key={x}>{x}</li>)}</ol>
        </>
      ) : (
        <p className="nt w-t">{method === 'recovery_key'
          ? '아직 본인 확인 질문이 없어요(예전 복구키만 있음). 질문을 등록하면 비밀번호를 잊었을 때 질문으로 다시 정할 수 있고, 이 PC에서는 예전 복구키를 더 쓰지 않아요.'
          : '본인 확인 질문이 없어요. 등록하지 않으면 비밀번호를 잊었을 때 자료를 열 수 없어요.'}</p>
      )}
      {save.isSuccess && <p className="nt ok-t">본인 확인 질문을 저장했어요. 이전 백업은 백업 당시 비밀번호나 당시 답으로 복원해요.</p>}
      {!editing ? (
        <div><button className="btn" onClick={() => { setEditing(true); save.reset(); }}>{method === 'questions' ? '질문·답 바꾸기' : '질문 등록하기'}</button></div>
      ) : (
        <form style={{ display: 'flex', flexDirection: 'column', gap: 10 }} onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <QuestionsFields value={qa} onChange={setQa} />
          <div className="f"><label htmlFor="qa-cur">현재 비밀번호</label>
            <input id="qa-cur" className="inp" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} /></div>
          {save.error ? <ErrorBanner error={save.error} /> : null}
          <div style={{ display: 'flex', gap: 8 }}>
            <button className="btn pri" type="submit" disabled={!cur || save.isPending}>저장</button>
            <button className="btn" type="button" onClick={() => { setEditing(false); setQa(emptyQA()); setCur(''); save.reset(); }}>취소</button>
          </div>
        </form>
      )}
    </div>
  );
}
