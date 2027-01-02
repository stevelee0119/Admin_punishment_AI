/** 문서와 사건 정보가 달라졌다는 알림(2027-01-02): 직접 고친 칸이 사건 정보와 어긋남 · 이미 전달한 문서의 내용이 바뀜. 고치는 것은 담당자가 정한다. */
export function ApartNotice({ title, items, hint }: { title: string; items?: string[]; hint?: string }) {
  if (!items?.length) return null;
  return (
    <div className="proc-warn" role="status">
      <b>{title}</b>
      <ul style={{ margin: '4px 0', paddingLeft: 18 }}>{items.map((t) => <li key={t}>{t}</li>)}</ul>
      {hint && <p>{hint}</p>}
    </div>
  );
}
