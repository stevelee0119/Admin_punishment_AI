import { useId, useState } from 'react';

/** 본인 확인 질문 3개(2026-12-05 사용자 결정: 복구키 대신). 답은 저장하지 않고 암호화 열쇠를 만드는 데만 쓴다. */
export const PRESET_QUESTIONS = [
  '처음 근무한 부대의 이름은?',
  '어릴 때 살던 동네 이름은?',
  '기억에 남는 선생님의 성함은?',
  '처음 받은 상장(포상)의 이름은?',
  '가장 좋아하는 음식은?',
  '처음 산 차의 차종은?',
  '어머니의 고향은?',
];
export const CUSTOM = '__custom__';

export type QA = { preset: string; custom: string; answer: string };
export const emptyQA = (): QA[] => [0, 1, 2].map((i) => ({ preset: PRESET_QUESTIONS[i], custom: '', answer: '' }));
export const questionText = (q: QA) => (q.preset === CUSTOM ? q.custom : q.preset).trim();
const norm = (t: string) => t.normalize('NFKC').replace(/\s+/g, '').toLowerCase();

/** 화면에서 먼저 막을 문제(서버도 같은 검사를 한다). 문제가 없으면 null. */
export function questionsProblem(qs: QA[]): string | null {
  const texts = qs.map(questionText);
  if (texts.some((t) => !t)) return '질문 3개를 모두 정해 주세요.';
  if (new Set(texts).size !== texts.length) return '서로 다른 질문 3개를 골라 주세요.';
  const ans = qs.map((q) => norm(q.answer));
  if (ans.some((a) => a.length < 2)) return '답은 띄어쓰기를 빼고 2자 이상으로 적어 주세요.';
  if (new Set(ans).size !== ans.length) return '질문마다 다른 답을 적어 주세요.';
  return null;
}
export const questionsBody = (qs: QA[]) => qs.map((q) => ({ question: questionText(q), answer: q.answer }));

export function QuestionsFields({ value, onChange }: { value: QA[]; onChange: (v: QA[]) => void }) {
  const id = useId();
  const [show, setShow] = useState(false);
  const set = (i: number, patch: Partial<QA>) => onChange(value.map((q, j) => (j === i ? { ...q, ...patch } : q)));
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {value.map((q, i) => (
        <fieldset key={i} className="qa-set">
          <legend>본인 확인 질문 {i + 1}</legend>
          <div className="f"><label htmlFor={`${id}-q${i}`}>질문</label>
            <select id={`${id}-q${i}`} className="inp" value={q.preset} onChange={(e) => set(i, { preset: e.target.value })}>
              {PRESET_QUESTIONS.map((p) => <option key={p} value={p} disabled={value.some((o, j) => j !== i && o.preset === p)}>{p}</option>)}
              <option value={CUSTOM}>직접 적기</option>
            </select></div>
          {q.preset === CUSTOM && (
            <div className="f"><label htmlFor={`${id}-c${i}`}>직접 적은 질문</label>
              <input id={`${id}-c${i}`} className="inp" maxLength={100} value={q.custom} onChange={(e) => set(i, { custom: e.target.value })}
                placeholder="나만 아는 내용을 묻는 질문" /></div>
          )}
          <div className="f"><label htmlFor={`${id}-a${i}`}>답 {i + 1}</label>
            <input id={`${id}-a${i}`} className="inp" type={show ? 'text' : 'password'} autoComplete="off" maxLength={100} value={q.answer}
              onChange={(e) => set(i, { answer: e.target.value })} placeholder="띄어쓰기·대소문자는 구분하지 않아요" /></div>
        </fieldset>
      ))}
      <label style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: 13.5 }}>
        <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> 답 보이기
      </label>
    </div>
  );
}
