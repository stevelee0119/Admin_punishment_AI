/** 작성 완료 때 남은 불일치 알림(2027-01-01 사용자 결정): 직접 고친 글과 사건 정보가 다르면 반드시 알리고, 확인했으면 그대로 완료할 수 있다. */
export function MismatchNotice({ items, pending, onAccept }: { items: string[]; pending: boolean; onAccept: () => void }) {
  return (
    <div className="proc-warn" role="alert">
      <b>작성 완료 전에 확인해 주세요</b>
      <ul style={{ margin: '4px 0', paddingLeft: 18 }}>{items.map((t) => <li key={t}>{t}</li>)}</ul>
      <p style={{ margin: '0 0 6px' }}>대화나 한글에서 고친 뒤 다시 ‘작성 완료’를 누르거나, 확인한 내용이면 그대로 완료하세요.</p>
      <button type="button" className="btn sm" disabled={pending} onClick={onAccept}>그대로 작성 완료</button>
    </div>
  );
}
