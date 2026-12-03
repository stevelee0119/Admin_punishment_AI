import { useQuery, useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';
import { Chip, ErrorBanner, Skeleton } from '../ui';

type Note = { id: string; article_ids: string[]; title: string; text: string; origin: string; active: boolean; kind: 'user' | 'package' };
type Fb = { id: string; case_internal_number: string | null; question: string; explanation: string; verdict: 'right' | 'wrong'; note: string | null; created_at: string };

/** 설정 › AI 설명 검토(2026-12-02 사용자 요청): 검토된 해석 메모와 사용자가 남긴 AI 설명 판정 기록.
 *  판정 기록은 평가 세트·추가 학습 자료로 쓸 수 있도록 모은다(이 PC의 암호화 저장소에만 있음, 백업에 포함). */
export function AiReviewCard() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['ai-review'], queryFn: async () => (await invoke<{ feedback: Fb[]; notes: Note[] }>('aiReview.list')).data });
  async function toggle(n: Note) {
    await invoke('aiReview.noteActive', { params: { noteId: n.id }, body: { active: !n.active }, idempotencyKey: newKey() });
    await qc.invalidateQueries({ queryKey: ['ai-review'] });
  }
  if (q.isLoading) return <div className="card"><Skeleton lines={4} /></div>;
  if (q.isError) return <div className="card"><ErrorBanner error={q.error} /></div>;
  const { feedback, notes } = q.data!;
  const wrong = feedback.filter((f) => f.verdict === 'wrong').length;
  return (
    <>
      <div className="card">
        <b>검토된 해석 메모</b>
        <p className="nt">사용자(법무 담당)가 확인한 해석입니다. 연결된 조문이 근거로 찾아지면 ‘사용자 확인 해석’으로 함께 보이고 AI 설명의 근거가 됩니다. 조문 원문이나 법무 검토 결과를 대신하지 않습니다.</p>
        {notes.length === 0 ? <p className="nt">저장된 메모가 없습니다. 대화에서 AI 설명에 ‘틀린 곳이 있어요’를 누르고 바른 해석을 적으면 저장할 수 있어요.</p> : (
          <table className="tbl"><tbody>
            {notes.map((n) => (
              <tr key={n.id}>
                <td style={{ width: '62%' }}><b>{n.title}</b><div className="nt">{n.text}</div><div className="nt">연결 조문: {n.article_ids.join(', ')} · {n.origin}</div></td>
                <td>{n.kind === 'package' ? <Chip>자료 패키지</Chip> : <Chip tone={n.active ? 'ok' : 'w'}>{n.active ? '사용 중' : '사용 안 함'}</Chip>}</td>
                <td>{n.kind === 'user' && <button className="btn sm" onClick={() => toggle(n)}>{n.active ? '사용 안 함' : '다시 사용'}</button>}</td>
              </tr>
            ))}
          </tbody></table>
        )}
      </div>
      <div className="card">
        <b>AI 설명 판정 기록</b>
        <p className="nt">대화에서 남긴 ‘설명이 맞아요/틀린 곳이 있어요’ 기록입니다(전체 {feedback.length}건, 틀림 {wrong}건). 평가 세트를 늘리거나 추가 학습 자료를 만들 때 씁니다.</p>
        {feedback.length > 0 && (
          <table className="tbl"><tbody>
            {feedback.slice(0, 50).map((f) => (
              <tr key={f.id}>
                <td style={{ whiteSpace: 'nowrap' }}>{f.created_at.slice(0, 10)}<div className="nt">{f.case_internal_number ?? ''}</div></td>
                <td><b>{f.question}</b>{f.note && <div className="nt">바른 해석: {f.note}</div>}</td>
                <td><Chip tone={f.verdict === 'right' ? 'ok' : 'w'}>{f.verdict === 'right' ? '맞음' : '틀림'}</Chip></td>
              </tr>
            ))}
          </tbody></table>
        )}
      </div>
    </>
  );
}
