/** /reminders 기한·확인사항(2026-12-05 사용자 승인 시안 1 다듬기; 머리 기간 아치는 시안 2 수정안, components/reminders/deadlineArcs).
 *  사건별 업무 일자를 처리 순서대로 보여 준다. 날짜는 대화에서 기록한 값만 쓰고 법정 기한을 계산해 새 날짜를 만들지 않는다.
 *  경고는 출석통지서가 위원회 개최 3일 전보다 늦게 도달한 경우뿐(군인 징계령 제9조제1항, 백엔드 계산). */
import { useLayoutEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { invoke } from '../lib/api';
import { BASE, HEIGHT, arcShapes } from '../components/reminders/deadlineArcs';

type CellState = 'done' | 'planned' | 'empty' | 'na' | 'late' | 'late_excused' | 'route';
/** label: 날짜 대신 보일 결정(불요구 사건의 '징계의결요구일' 칸), sub: 날짜 아래 덧붙임('(서면경고)') — 2026-12-14 사용자 요청 */
type Cell = { key: string; step: number; value: string | null; state: CellState; next?: boolean; note?: string; label?: string; sub?: string };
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

/** 단계 이름·진행 선과 절차 사이 기간 아치(시안 2 수정안). 칸 위치는 아래 열 머리글에서 잰다.
 *  열 머리글 줄은 이 칸보다 뒤에 있어, 부모가 넘긴 ref는 이 칸의 layout effect가 돌 때 아직 비어 있다(React는 앞 형제부터 처리).
 *  개발 서버는 StrictMode가 effect를 두 번 돌려 두 번째에 그려졌지만 설치본(배포 빌드)은 한 번만 돌아 아치가 비었다(2026-12-06 사용자 점검).
 *  그래서 이 칸이 속한 머리(thead)에서 열 머리글을 직접 찾는다. */
export function PhaseArcs() {
  const cell = useRef<HTMLTableCellElement>(null);
  const [geo, setGeo] = useState<{ x: Record<string, number>; w: number }>({ x: {}, w: 0 });
  useLayoutEffect(() => {
    const c = cell.current;
    const head = c?.closest('thead');
    if (!c || !head) return;
    const ths = Array.from(head.querySelectorAll<HTMLTableCellElement>('tr.cols th[data-k]'));
    const measure = () => {
      const left = c.getBoundingClientRect().left;
      const x: Record<string, number> = {};
      ths.forEach((th) => { x[th.dataset.k!] = th.getBoundingClientRect().left - left + 10; });
      setGeo({ x, w: c.clientWidth });
    };
    measure();
    const ro = new ResizeObserver(measure);
    [c, ...ths].forEach((el) => ro.observe(el));
    return () => ro.disconnect();
  }, []);
  const { x, w } = geo;
  const ready = w > 0 && PHASES.every(([, ks]) => x[ks[0]] !== undefined);
  const shapes = ready ? arcShapes(x) : [];
  return (
    <th ref={cell} className="rm-arcs" colSpan={PHASES.flatMap(([, ks]) => ks).length}>
      {ready && (
        <svg width={w} height={HEIGHT} viewBox={`0 0 ${w} ${HEIGHT}`} role="img"
          aria-label={`업무 단계와 기간: ${shapes.map((s) => `${s.spec.title}`).join(', ')}`}>
          {shapes.map((s) => (
            <g key={s.spec.key} className={`arc ${s.spec.key}`}>
              <title>{s.spec.title}</title>
              <path d={s.d} className={s.spec.backward ? 'back' : undefined} />
              <circle cx={s.x0} cy={BASE} r={3.5} />
            </g>
          ))}
          {PHASES.map(([name, ks], i) => {
            const x0 = x[ks[0]], x1 = i < PHASES.length - 1 ? x[PHASES[i + 1][1][0]] - 14 : w - 16;
            return (
              <g key={name} className="phase">
                <line x1={x0 + 8} y1={BASE} x2={x1} y2={BASE} />
                <circle cx={x0 + 3} cy={BASE} r={5} />
                <text x={x0} y={BASE - 14}>{name}</text>
              </g>
            );
          })}
          {shapes.map((s) => (
            <g key={s.spec.key} className={`tag ${s.spec.key}`} aria-hidden="true">
              <text className="law" x={s.tagX} y={s.tagY - 11}>{s.spec.law}</text>
              <text className="lbl" x={s.tagX} y={s.tagY + 4}>{s.spec.label}</text>
            </g>
          ))}
        </svg>
      )}
    </th>
  );
}

function DateText({ value }: { value: string }) {
  const [d, t] = value.split(' ');
  const [y, m, day] = d.split('-').map(Number);
  const year = y !== new Date().getFullYear() ? `${y}. ` : '';
  return <>{`${year}${m}. ${day}.`}{t && <time>{t}</time>}</>;
}

function CellView({ c }: { c: Cell }) {
  if (c.state === 'na') return <span className="rm-na">해당 없음</span>;
  if (c.state === 'route') return <span className="rm-route">{c.label}</span>;
  if (c.state === 'late' && c.value)
    return <span className="rm-flag" title="출석통지서가 개최 3일 전보다 늦게 도달했어요(군인 징계령 제9조제1항)"><DateText value={c.value} /></span>;
  // 통지 관련 특별한 사정을 기록한 경우: 주황 '사유 있음'(2026-12-13 사용자 요청)
  if (c.state === 'late_excused' && c.value)
    return <span className="rm-flag excused" title={`출석통지서가 개최 3일 전보다 늦게 도달했어요(군인 징계령 제9조제1항). 기록한 특별한 사정: ${c.note ?? ''}`}><DateText value={c.value} /></span>;
  if (c.state === 'done' && c.value) return <span className="rm-dt"><DateText value={c.value} />{c.sub && <small className="rm-sub">{c.sub}</small>}</span>;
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
                <PhaseArcs />
              </tr>
              <tr className="cols">
                <th className="first">사건</th>
                {keys.map((k) => <th key={k} data-k={k}>{HEAD[k]}</th>)}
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
          <span><svg className="rm-key" width="22" height="6" aria-hidden="true"><line x1="1" y1="3" x2="21" y2="3" /></svg> 앞 절차부터 세는 기간</span>
          <span><svg className="rm-key back" width="22" height="6" aria-hidden="true"><line x1="1" y1="3" x2="21" y2="3" /></svg> 위원회 개최일부터 거꾸로 세는 기한</span>
          <span><span className="rm-flag">12. 6.</span> 출석통지서가 개최 3일 전보다 늦게 도달 · 군인 징계령 제9조제1항 확인</span>
          <span><span className="rm-flag excused">12. 6.</span> 늦게 도달했지만 통지 관련 특별한 사정을 기록함</span>
        </div>
      </div>
      <p className="rm-caption">
        사건을 누르면 그 사건의 지금 단계 대화로 이동합니다. 날짜는 대화에서 기록한 값만 보여 주며, 법정 기한을 계산해 새 날짜를 만들지 않습니다.
        연도는 올해가 아닐 때만 붙입니다.
        위 아치는 훈령이 정한 절차 사이 기간을 설명하는 그림입니다. 30일은 위원회 의결로 연장되거나 중지 기간이 빠질 수 있고(훈령 제38조),
        25일은 의결서 송부 10일과 의결서를 받은 날부터 조치 15일을 더한 최장 기간입니다(훈령 제39조·제44조제1항).
        피해자 안내 3일은 피해자가 개최일시 안내를 신청한 사건에만 해당합니다(훈령 제27조제1항).
      </p>
    </main>
  );
}
