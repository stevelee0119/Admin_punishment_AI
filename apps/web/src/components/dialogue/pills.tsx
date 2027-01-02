import { useState } from 'react';

const ISO = /^(\d{4})-(\d{2})-(\d{2})( \d{2}:\d{2})?$/;

/** 반영한 값의 화면 표시: 날짜는 '2026. 12. 1.', 긴 글은 줄인다. */
export function pillValue(v: unknown): string {
  if (Array.isArray(v)) return v.join(', ');
  const s = String(v ?? '');
  const m = ISO.exec(s);
  if (m) return `${+m[1]}. ${+m[2]}. ${+m[3]}.${m[4] ?? ''}`;
  return s.length > 26 ? s.slice(0, 25) + '…' : s;
}

const PILL_MAX = 8;

/** 반영한 값 표시: 8개가 넘으면 앞 8개만 보이고 '+N개 더 보기'로 펼친다(예전에는 9개 이상이면 모두 숨겼다, 2026-12-15 외부 감사). */
export function AppliedPills({ pills }: { pills: any[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? pills : pills.slice(0, PILL_MAX);
  return (
    <div className="pills">
      {shown.map((x) => <span key={x.path} className="pill"><span className="pl">{x.label}</span>{pillValue(x.shown ?? x.new)}</span>)}
      {pills.length > PILL_MAX && (
        <button type="button" className="btn plain sm" style={{ padding: 0, minHeight: 0 }} onClick={() => setAll(!all)}>
          {all ? '접기' : `+${pills.length - PILL_MAX}개 더 보기`}
        </button>
      )}
    </div>
  );
}
