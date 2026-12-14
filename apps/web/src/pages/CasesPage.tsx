import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import { STEP_TITLES, caseName, type CaseRow } from '../lib/types';
import { Chip, ErrorBanner, Skeleton } from '../components/ui';
import { useCreateCase } from '../components/AppShell';
import { DeleteCaseButton } from '../components/case/CaseDelete';

const LIFECYCLE: Record<string, { label: string; tone: 'brand' | 'ok' | 'w' | 'e' }> = {
  active: { label: '진행 중', tone: 'brand' }, waiting: { label: '회신 대기', tone: 'w' }, suspended: { label: '중지', tone: 'w' },
  transferred: { label: '이송', tone: 'w' }, closed: { label: '종결', tone: 'ok' }, archived: { label: '보관', tone: 'ok' },
};

function fmt(ts: string) {
  const d = new Date(ts);
  return isNaN(+d) ? ts : d.toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });
}

/** /cases 사건 목록 (시안 D, PRD §3.8). */
export function CasesPage() {
  const nav = useNavigate();
  const create = useCreateCase();
  const [q, setQ] = useState('');
  const [lifecycle, setLifecycle] = useState('');
  const [step, setStep] = useState('');
  const list = useQuery({
    queryKey: ['cases', q, lifecycle, step],
    queryFn: async () => (await invoke<CaseRow[]>('cases.list', { query: { q, lifecycle, step } })).data,
  });
  return (
    <main className="mn">
      <header className="hd"><h1>사건 목록</h1><span className="sp" /></header>
      <div className="card" style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <label className="sr-only" htmlFor="q">검색</label>
        <input id="q" className="inp" style={{ flex: 1, minWidth: 200 }} placeholder="이름·내부번호·공식번호 검색" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="sr-only" htmlFor="lc">상태</label>
        <select id="lc" className="inp" style={{ width: 140 }} value={lifecycle} onChange={(e) => setLifecycle(e.target.value)}>
          <option value="">상태 전체</option>
          {Object.entries(LIFECYCLE).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </select>
        <label className="sr-only" htmlFor="stp">단계</label>
        <select id="stp" className="inp" style={{ width: 200 }} value={step} onChange={(e) => setStep(e.target.value)}>
          <option value="">단계 전체</option>
          {STEP_TITLES.map((t, i) => <option key={t} value={i + 1}>{i + 1} {t}</option>)}
        </select>
        <button className="btn pri" disabled={create.isPending} onClick={() => create.mutate()}>새 사건</button>
      </div>
      <div className="card" style={{ flex: 1 }}>
        {list.isLoading ? <Skeleton lines={4} /> : list.isError ? <ErrorBanner error={list.error} onRetry={() => list.refetch()} /> : (
          list.data!.length === 0 ? (
            <div style={{ padding: 16 }}>
              <p className="nt" style={{ fontSize: 14 }}>
                {q || lifecycle || step ? '조건에 맞는 사건이 없습니다. 검색어를 바꾸거나 새 사건을 시작하세요.' : '저장된 사건이 없습니다. 새 사건을 시작해 주세요.'}
              </p>
            </div>
          ) : (
            <div className="tbl-wrap">
              <table className="tbl">
                <thead><tr><th>사건명</th><th>내부번호</th><th>현재 단계</th><th>상태</th><th>최근 수정</th><th><span className="sr-only">작업</span></th></tr></thead>
                <tbody>
                  {list.data!.map((c) => (
                    <tr key={c.id}>
                      <td><b>{caseName(c)}</b>{c.possible_duplicate && <> <Chip tone="w">같은 이름 사건 있음</Chip></>}</td>
                      <td className="nw">{c.internal_number}</td>
                      <td>{c.current_step} {STEP_TITLES[c.current_step - 1]}</td>
                      <td><Chip tone={LIFECYCLE[c.lifecycle]?.tone}>{LIFECYCLE[c.lifecycle]?.label ?? c.lifecycle}</Chip></td>
                      <td className="nw">{fmt(c.updated_at)}</td>
                      <td className="nw"><button className="btn sm" onClick={() => nav(`/cases/${c.id}/steps/${c.current_step}`)}>이어서 작업</button>{' '}<DeleteCaseButton c={c} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}
        <p className="nt" style={{ marginTop: 8 }}>정렬: 최근 수정순. 같은 이름이 있어도 자동으로 합치지 않으며 중복 가능성만 안내합니다.</p>
      </div>
    </main>
  );
}
