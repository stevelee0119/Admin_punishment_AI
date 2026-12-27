import { useState } from 'react';
import { ErrorBanner } from '../ui';

/** 수신처 후보 등록(§4.12). 검증된 디렉터리가 아니라 사용자가 확인한 값이다. */
export function RoutesCard({ values, onSave, pending, error }: { values: { purpose: string; destination: string }[]; onSave: (v: { purpose: string; destination: string }[]) => void; pending: boolean; error: unknown }) {
  const P: Record<string, string> = { approval: '승인 건의', order: '인사명령 통보', edu: '입소 의뢰', report: '결과보고', numbering: '징계번호 부여', appeal: '항고 접수' };
  const [rows, setRows] = useState(values.length ? values : [{ purpose: 'report', destination: '' }]);
  return (
    <div className="card">
      <b>자주 쓰는 수신처</b>
      <p className="nt">부대 이름에서 수신처를 추정하지 않아요. 여기 등록한 값은 ‘사용자가 확인한 후보’로만 보이고, 사건마다 확인한 뒤 문서에 들어가요. 등록을 바꿔도 기존 사건·문서는 바뀌지 않아요.</p>
      {rows.map((r, i) => (
        <div key={i} className="row" style={{ minHeight: 0, gap: 6, marginTop: 4 }}>
          <label className="sr-only" htmlFor={`rt-p-${i}`}>목적</label>
          <select id={`rt-p-${i}`} className="inp" style={{ width: 160 }} value={r.purpose} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, purpose: e.target.value } : x)))}>
            {Object.entries(P).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <label className="sr-only" htmlFor={`rt-d-${i}`}>수신처</label>
          <input id={`rt-d-${i}`} className="inp" style={{ flex: 1 }} maxLength={200} value={r.destination} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, destination: e.target.value } : x)))} />
          <button className="btn sm" onClick={() => setRows(rows.filter((_, j) => j !== i))}>빼기</button>
        </div>
      ))}
      {error ? <ErrorBanner error={error} /> : null}
      <div style={{ display: 'flex', gap: 8, marginTop: 6 }}>
        <button className="btn sm" onClick={() => setRows([...rows, { purpose: 'report', destination: '' }])}>줄 추가</button>
        <button className="btn pri sm" disabled={pending} onClick={() => onSave(rows.filter((r) => r.destination.trim()))}>저장</button>
      </div>
    </div>
  );
}
