import { LicensesCard } from '../components/LicensesCard';

/** /help 도움말 (시안 J, PRD §2.1). */
export function HelpPage() {
  return (
    <main className="mn">
      <header className="hd"><h1>도움말</h1><span className="sp" /></header>
      <div className="g2">
        <div className="card">
          <b>초안, 완료, 예외의 의미</b>
          <table className="tbl"><tbody>
            <tr><td><b>작성 완료</b></td><td>선택한 버전의 필수값이 채워지고 사용자가 초안을 확인한 상태입니다. 결재·서명·교부 완료는 아닙니다.</td></tr>
            <tr><td><b>단계 진행</b></td><td>다음 안내 화면으로 이동한 것입니다. 실제 절차가 모두 수행됐다는 뜻은 아닙니다.</td></tr>
            <tr><td><b>예외 진행</b></td><td>사유를 남기고 넘어간 것입니다. 미충족 항목과 문서 누락은 그대로 남습니다.</td></tr>
            <tr><td><b>확인 필요</b></td><td>법무 검토를 마친 기준이 없거나 입력이 부족해 프로그램이 판단하지 않은 항목입니다. 적법·위법을 뜻하지 않습니다.</td></tr>
          </tbody></table>
        </div>
        <div className="card">
          <b>오프라인 사용</b>
          <p className="nt" style={{ fontSize: 14 }}>이 프로그램은 인터넷 없이 동작합니다. 생성한 HWPX는 설치된 한컴 한글에서 편집하고, 편집한 내용은 앱에 자동 반영되지 않습니다. 앱에서 다시 만들면 새 버전 파일이 생깁니다.</p>
          <b>근거 자료의 종류</b>
          <p className="nt" style={{ fontSize: 14 }}>법률·대통령령·국방부령·국방부 훈령은 효력이 서로 다릅니다. 인사혁신처 편람·예규는 국가공무원 대상 참고자료로, 군인 사건에 바로 적용되는 근거가 아닙니다. 법령은 공포된 원문 그대로이며, 편람 등 참고자료는 근거 법령이 아니라는 표시를 붙여 보여 줍니다.</p>
          <b>규정 질문과 AI 설명</b>
          <p className="nt" style={{ fontSize: 14 }}>대화 중 규정을 물으면 관련 조문 원문을 찾아 보여 주고, 답이 되는 문장을 강조합니다. AI 모델(A.X 4.0 Light) 묶음을 설치한 PC에서는 그 위에 근거 번호가 붙은 ‘AI 설명’이 함께 나옵니다. 같은 모델이 대화에서 사건 정보를 정리하는 일도 맡습니다.
            AI 설명은 틀릴 수 있어(실측에서 39개 중 3~4개가 뜻이 바뀜) 항상 ‘원문 확인 필요’로 표시되며, 반드시 아래 원문과 강조 문장으로 확인해야 합니다. 원문에 없는 숫자가 들어간 설명은 보이지 않습니다.</p>
          <b>최소·권장 사양</b>
          <p className="nt" style={{ fontSize: 14 }}>최소: AVX 지원 CPU(Intel 2세대·2011년 이후) · 4스레드 이상 · 메모리 16GB · 여유 공간 15GB(AI 설명 모델이 메모리를 약 7.6GB 씁니다).
            권장: AVX2 지원 CPU(Intel 4세대·2013년 이후) · 4코어 이상 · 메모리 16GB. 운영체제는 Windows 11 64비트.
            기준은 ‘첫 응답 30초 이내, 같은 단계 이후 응답 15초 이내’이며 실측으로 정했습니다. 최소 사양에 못 미치는 PC에서도 AI는 켜져 있지만 응답이 매우 느릴 수 있습니다.
            이 PC의 점검 결과는 ‘설정 › AI·PC 사양’에서 볼 수 있어요.</p>
          <b>지원 정보</b>
          <p className="nt" style={{ fontSize: 14 }}>프로그램 버전 0.1.0 (개발 시제품). 자료 패키지 버전은 ‘법령·서식’ 화면에서 확인할 수 있습니다.</p>
        </div>
        <LicensesCard />
      </div>
    </main>
  );
}
