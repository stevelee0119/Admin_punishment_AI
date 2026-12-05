import type { Precedent } from '../../lib/types';
import { Chip } from '../ui';

/** 참고 판례 한 건(사용자 제공 정리, 판결 원문 전체 아님). 근거 탭과 규정 질문 답변에서 같이 쓴다. */
export function PrecedentItem({ p }: { p: Precedent }) {
  return (
    <details className="dc">
      <summary style={{ cursor: 'pointer' }}>
        <span style={{ fontWeight: 700, fontSize: 14 }}>{p.court} {p.date} {p.case_no}</span>{' '}
        <Chip tone={p.kind === '대법원' ? 'brand' : 'w'}>{p.kind === '참고' ? '참고(군인 징계 아님)' : p.kind}</Chip>
        <div className="nt">{p.stage}</div>
      </summary>
      {p.related && <p className="nt">{p.related}</p>}
      <p style={{ margin: '4px 0', fontSize: 13 }}><b>사안</b> {p.facts}</p>
      <p style={{ margin: '4px 0', fontSize: 13 }}><b>판단(사용자 정리)</b> {p.holding}</p>
      {p.quotes.map((q, i) => <div key={i} className="quote" style={{ fontSize: 13 }}>“{q}” <span className="nt">· {p.checked_against ? `대조 자료: ${p.checked_against}` : '판결 원문 대조 전'}</span></div>)}
      <p style={{ margin: '4px 0', fontSize: 13 }}><b>의미</b> {p.meaning} <span className="nt">(사용자 확인 해석 · 판결 원문 아님)</span></p>
      {p.law_note && <p className="nt"><b>당시 법령</b> {p.law_note}</p>}
      {p.finality && <p className="nt"><b>심급·확정</b> {p.finality}</p>}
      <p className="nt"><b>확인 상태</b> {p.checked_against ? `[${p.checked_against}] ` : ''}{p.verification}{p.url ? <> · <span>{p.url}</span></> : null}</p>
    </details>
  );
}

/** 판례 묶음: 제목('참고 판례 · 이 사건 판단 아님') + 안내 + 목록 */
export function PrecedentList({ label, notice, items }: { label: string; notice?: string; items: Precedent[] }) {
  if (!items.length) return null;
  return (
    <section aria-label="참고 판례" style={{ marginTop: 8 }}>
      <b style={{ fontSize: 14 }}>{label}</b>
      {notice && <p className="nt" style={{ margin: '2px 0 4px' }}>{notice}</p>}
      {items.map((p) => <PrecedentItem key={p.id} p={p} />)}
    </section>
  );
}
