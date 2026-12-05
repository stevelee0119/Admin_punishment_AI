/** /reminders 기한·확인사항(2026-12-05 사용자 승인 시안 1 다듬기).
 *  사건별 업무 일자를 처리 순서대로 보여 준다. 날짜는 대화에서 기록한 값만 쓰고 법정 기한을 계산해 새 날짜를 만들지 않는다.
 *  경고는 출석통지서가 위원회 개최 3일 전보다 늦게 도달한 경우뿐(군인 징계령 제9조제1항, 백엔드 계산). */
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { invoke } from '../lib/api';

type CellState = 'done' | 'planned' | 'empty' | 'na' | 'late';
type Cell = { key: string; step: number; value: string | null; state: CellState; next?: boolean };
type Row = {
  id: string; official_number: string | null; rank: string | null; name: string | null;
  charge: string | null; more_charges: number; current_step: number; done: boolean; cells: Cell[];
};
type Overview = { rows: Row[]; counts: { active: number; done: number } };

// 열 머리글(백엔드 COLUMNS 순서와 같아야 함)
const HEAD: Record<string, string> = {
  referral: '징계의결 요구일', attend: '출석통지서 교부', notice: '요구 고지서 교부', victim: '피해자 안내서 교부',
  hearing: '위원회 개최', action: '지휘관 조치일', delivered: '처분서 교부', order: '명령 발령', report: '최종 결과보고',
};
const PHASES: [string, string[]][] = [
  ['요구·통지', ['referral', 'attend', 'notice', 'victim']],
  ['심의', ['hearing']],
  ['조치·처분', ['action', 'delivered', 'order']],
  ['보고', ['report']],
];

function DateText({ value }: { value: string }) {
  const [d, t] = value.split(' ');
  const [y, m, day] = d.split('-').map(Number);
  const year = y !== new Date().getFullYear() ? `${y}. ` : '';
  return <>{`${year}${m}. ${day}.`}{t && <time>{t}</time>}</>;
}

function CellView({ c }: { c: Cell }) {
  if (c.state === 'na') return <span className="rm-na">해당 없음</span>;
  if (c.state === 'late' && c.value)
    return <span className="rm-flag" title="출석통지서가 개최 3일 전보다 늦게 도달했어요(군인 징계령 제9조제1항)"><DateText value={c.value} /></span>;
  if (c.state === 'done' && c.value) return <span className="rm-dt"><DateText value={c.value} /></span>;
  if (c.next) return (
    <span className="rm-next-wrap">
      <span className="rm-next">다음</span>
      {c.state === 'planned' && c.value && <span className="rm-plan">예정 <DateText value={c.value} /></span>}
    </span>
  );
  if (c.state === 'planned' && c.value) return <span className="rm-plan">예정 <DateText value={c.value} /></span>;
  return <span className="rm-empty" aria-label="아직" />;
}

export function RemindersPage() {
  const nav = useNavigate();
  const [showDone, setShowDone] = useState(false);
  const q = useQuery({ queryKey: ['reminders'], queryFn: async () => (await invoke<Overview>('reminders.overview', {})).data });
  const rows = (q.data?.rows ?? []).filter((r) => r.done === showDone);
  const counts = q.data?.counts ?? { active: 0, done: 0 };
  const keys = PHASES.flatMap(([, ks]) => ks);

  return (
    <main className="mn rm">
      <header className="hd">
        <h1>기한·확인사항</h1><span className="sp" />
        <div className="rm-seg" role="group" aria-label="사건 보기">
          <button type="button" aria-pressed={!showDone} onClick={() => setShowDone(false)}>진행 중<b>{counts.active}</b></button>
          <button type="button" aria-pressed={showDone} onClick={() => setShowDone(true)}>완료<b>{counts.done}</b></button>
        </div>
      </header>

      <div className={`rm-sheet${showDone ? ' fin' : ''}`}>
        <div className="rm-scroll">
          <table>
            <thead>
              <tr className="phase">
                <th className="first" />
                {PHASES.map(([name, ks]) => <th key={name} className="ph" colSpan={ks.length}>{name}</th>)}
              </tr>
              <tr className="cols">
                <th className="first">사건</th>
                {keys.map((k) => <th key={k}>{HEAD[k]}</th>)}
              </tr>
            </thead>
            <tbody>
              {q.isLoading && <tr><td className="first rm-msg" colSpan={keys.length + 1}>불러오는 중…</td></tr>}
              {!q.isLoading && rows.length === 0 && (
                <tr><td className="first rm-msg" colSpan={keys.length + 1}>
                  {showDone ? '완료된 사건이 없어요.' : '진행 중인 사건이 없어요. 사건 목록에서 새 사건을 시작하세요.'}
                </td></tr>
              )}
              {rows.map((r) => {
                const who = [r.rank, r.name].filter(Boolean).join(' ') || '대상자 미입력';
                const charge = r.charge ? (r.more_charges ? `${r.charge} 외 ${r.more_charges}건` : r.charge) : '징계건명 미정';
                return (
                  <tr key={r.id}>
                    <td className="first">
                      <a className="rm-case" href={`#/cases/${r.id}/steps/${r.current_step}`}
                        onClick={(e) => { e.preventDefault(); nav(`/cases/${r.id}/steps/${r.current_step}`); }}>
                        <span className="id">{r.official_number ? r.official_number : <span className="none">번호 없음</span>} {who}</span>
                        <span className="name">{charge}</span>
                      </a>
                      <span className="rm-go">{r.done ? '사건 기록 열기' : `${r.current_step}단계 이어서 진행`}</span>
                    </td>
                    {keys.map((k) => {
                      const c = r.cells.find((x) => x.key === k);
                      return <td key={k}>{c && <CellView c={c} />}</td>;
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="rm-notes">
          <span><span className="rm-dt">12. 3.</span> 처리한 일</span>
          <span><span className="rm-next">다음</span> 다음에 할 일</span>
          <span><span className="rm-empty" /> 아직</span>
          <span><span className="rm-flag">12. 6.</span> 출석통지서가 개최 3일 전보다 늦게 도달 · 군인 징계령 제9조제1항 확인</span>
        </div>
      </div>
      <p className="rm-caption">
        사건을 누르면 그 사건의 지금 단계 대화로 이동합니다. 날짜는 대화에서 기록한 값만 보여 주며, 법정 기한을 계산해 새 날짜를 만들지 않습니다.
        연도는 올해가 아닐 때만 붙입니다.
      </p>
    </main>
  );
}
