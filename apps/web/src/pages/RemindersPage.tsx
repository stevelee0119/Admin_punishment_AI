/** /reminders 기한·확인사항 (시안 G, PRD §3.8).
 *  기한 날짜는 계산 근거가 검토된 규칙이 있을 때만 표시한다. 현재 검토 완료된 기한 규칙이 없으므로 날짜를 만들지 않는다. */
export function RemindersPage() {
  return (
    <main className="mn">
      <header className="hd"><h1>기한·확인사항</h1><span className="sp" /></header>
      <div className="card">
        <table className="tbl">
          <thead><tr><th>사건</th><th>확인 항목</th><th>기한</th><th>근거</th></tr></thead>
          <tbody>
            <tr><td colSpan={4} className="nt" style={{ padding: 16 }}>
              표시할 기한이 없습니다. 법무 검토를 마친 기한 규칙이 아직 없어 날짜를 계산하지 않습니다. 각 사건의 ‘점검’ 탭에서 ‘확인 필요’ 항목을 볼 수 있습니다.
            </td></tr>
          </tbody>
        </table>
        <p className="nt" style={{ marginTop: 8 }}>
          기한 날짜는 계산 근거가 검토된 경우에만 표시하고, 근거가 부족하면 “확인 필요”로 보여줍니다. 3일 이내 강조는 화면 설정이며 법정 기한 판단이 아닙니다. 담당자별 수행 현황은 보여주지 않습니다.
        </p>
      </div>
    </main>
  );
}
