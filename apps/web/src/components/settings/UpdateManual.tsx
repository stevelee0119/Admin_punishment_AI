/**
 * 운영자용: 자료 업데이트판(.daup) 만드는 방법(2026-12-04 사용자 요청: 설정 › 자료 업데이트 아래 빈 공간에 보이기).
 * 내용은 scripts/update_keys.py·scripts/sign_update.py·backend/app/updates/service.py의 실제 동작과 같아야 한다.
 */
const code: React.CSSProperties = {
  display: 'block', whiteSpace: 'pre-wrap', wordBreak: 'break-all', fontFamily: 'Consolas, "D2Coding", monospace', fontSize: 12,
  background: 'var(--bg-2, rgba(0,0,0,.04))', border: '1px solid var(--line, rgba(0,0,0,.1))', borderRadius: 6, padding: '6px 8px', margin: '4px 0',
};

export function UpdateManual() {
  return (
    <section className="card" aria-labelledby="upm-title" style={{ fontSize: 13, lineHeight: 1.65 }}>
      <b id="upm-title">운영자용 · 자료 업데이트판 만드는 방법</b>
      <p className="nt">법령이 개정되거나 교재 내용이 바뀌었을 때 운영자가 발행 담당 PC에서 업데이트 파일(.daup)을 만들어 사용자에게 나눠 주는 절차예요.
        사용자는 위 <b>[파일 선택]</b>으로 받은 파일을 골라 적용해요. 명령은 프로그램 소스 폴더(저장소)에서 Python 3로 실행해요.</p>

      <h4 style={{ margin: '10px 0 2px' }}>1. 서명 키 만들기 — 처음 한 번</h4>
      <p style={{ margin: 0 }}>업데이트 파일은 발행자 서명이 있어야 적용돼요. 발행 담당 PC(인터넷에 연결하지 않은 PC 권장)에서 서명 키를 만들어요.</p>
      <code style={code}>python -I scripts/update_keys.py --out D:\secure\da-update-2027.key --key-id prod-2027</code>
      <ul style={{ margin: '2px 0', paddingLeft: 18 }}>
        <li>키를 만들 때 암호를 두 번 물어요. 서명할 때마다 이 암호가 필요하고, 잊으면 그 키는 쓸 수 없어요.</li>
        <li>개인키 파일(.key)은 저장소 밖에만 만들어져요. 이 파일이 있으면 누구나 업데이트를 만들 수 있으니 보안 USB 등에 따로 보관하고, 공유 폴더·메일에 두지 마세요.</li>
        <li>화면에 나온 <code>"prod-2027": "…"</code>(공개키)를 <code>packages/content/trusted_keys.json</code>의 <code>keys</code>에 넣고 설치본을 다시 빌드·배포해요.
          공개키가 들어간 설치본을 쓰는 PC만 이 키로 서명한 업데이트를 받아들여요. 지금 배포본에는 공개키가 아직 등록되어 있지 않아요.</li>
      </ul>

      <h4 style={{ margin: '10px 0 2px' }}>2. 자료 패키지 폴더 준비</h4>
      <p style={{ margin: 0 }}><b>법령이 개정되었을 때</b> — 바뀐 원문을 <code>packages/content/raw/</code>에 넣고 버전을 올려 자료 패키지를 다시 만들어요.</p>
      <code style={code}>python3 -I scripts/build_content_package.py --version 0.2.0</code>
      <p style={{ margin: 0 }}><b>교재 내용이 바뀌었을 때</b>(추가·삭제·수정) — 고친 교재 HWPX 파일 전체로 버전을 올려 다시 만들어요. 문서 이름(<code>--name</code>)은 처음과 같게 둬요.</p>
      <code style={code}>python3 -I scripts/build_guide_package.py D:\교재\징계업무_보충교재_2판.hwpx --name "징계업무 보충교재" --version 0.2.0</code>
      <ul style={{ margin: '2px 0', paddingLeft: 18 }}>
        <li>업데이트는 그 자료를 <b>통째로 바꿔요</b>. 새 파일에 없는 조문·대목은 사용자 PC에서도 지워지고, 새로 넣은 것은 더해지고, 고친 것은 바뀌어요. 바뀐 부분만 따로 보낼 필요가 없어요.</li>
        <li>법령과 교재는 서로 다른 자료라서 .daup도 따로 만들어요(바뀐 쪽만).</li>
        <li>검색 색인은 업데이트 파일에 넣지 않아요. 적용한 PC가 바뀐 대목만 스스로 다시 계산해요(백그라운드, 대목 100개에 수십 초 수준). 계산이 끝나기 전에도 낱말 검색은 바로 되고, 진행 상황은 <b>환경 확인</b>에 보여요.</li>
      </ul>
      <ul style={{ margin: '2px 0', paddingLeft: 18 }}>
        <li>결과 폴더(예: <code>packages/content/dev-package</code>)에 <code>package.json</code>·<code>articles.json</code>(필수), <code>attachments.json</code>(선택)이 있어야 해요. 이 세 파일 밖의 파일은 넣을 수 없어요.</li>
        <li><code>package.json</code>의 <code>package_id</code>는 설치된 자료와 같게 두고, <code>version</code>은 설치된 버전보다 높여요(위 <code>--version</code>, 예: 0.1.0 → 0.2.0). 같거나 낮으면 사용자 PC에서 거절돼요.</li>
        <li><code>review_state</code>는 draft·under_review·reviewed 중 하나예요. 이미 ‘reviewed’인 자료를 검토 전 자료로 덮어쓸 수는 없어요.</li>
        <li>조문마다 id·doc_id·document_name·document_kind·article_locator·text·source_url·source_origin·retrieved_at·review_state가 비어 있으면 안 돼요.</li>
      </ul>

      <h4 style={{ margin: '10px 0 2px' }}>3. 서명해서 .daup 만들기</h4>
      <code style={code}>python -I scripts/sign_update.py --pkg packages/content/dev-package --key D:\secure\da-update-2027.key --key-id prod-2027 --out content-2027-01.daup</code>
      <ul style={{ margin: '2px 0', paddingLeft: 18 }}>
        <li><code>--key-id</code>는 1단계에서 정한 이름과 같아야 해요. 같은 이름의 출력 파일이 있으면 덮어쓰지 않고 멈춰요.</li>
        <li>필요하면 <code>--min-app-version 0.2.0</code>처럼 이 업데이트를 받을 수 있는 최소 앱 버전을 정해요.</li>
      </ul>

      <h4 style={{ margin: '10px 0 2px' }}>4. 배포·적용 확인</h4>
      <ul style={{ margin: '2px 0', paddingLeft: 18 }}>
        <li>만든 .daup 파일을 반입 절차에 따라 사용자 PC로 옮겨요. 파일을 고치면 서명 검사에서 거절돼요.</li>
        <li>먼저 시험 PC에서 <b>설정 › 자료 업데이트 › [파일 선택]</b>으로 골라 검사 결과(버전, 조문·대목 추가·변경·삭제 수)를 확인하고 <b>[업데이트 적용]</b>해 보세요.</li>
        <li>적용하면 자동으로 안전 백업(업데이트 전)을 만들고, 이미 만든 문서와 사건별 수신처는 바뀌지 않아요.</li>
      </ul>

      <h4 style={{ margin: '10px 0 2px' }}>거절될 때</h4>
      <ul style={{ margin: '2px 0', paddingLeft: 18 }}>
        <li>‘신뢰하는 서명 키로 서명된 패키지가 아닙니다’ — 사용자 PC 설치본에 그 공개키가 없어요(1단계 확인).</li>
        <li>‘서명 검증에 실패했습니다’ — 서명 뒤 파일이 바뀌었거나 다른 키로 서명했어요. 3단계를 다시 해요.</li>
        <li>‘이미 같은 버전 이상이 설치되어 있습니다’ — package.json의 version을 올려요.</li>
        <li>‘manifest의 파일 목록과 실제 파일이 다르거나…’ — 허용된 세 파일만 넣었는지 확인해요.</li>
      </ul>
      <p className="nt" style={{ marginTop: 6 }}>서식 파일(HWPX) 자체와 AI 모델은 이 업데이트로 바꾸지 않아요. 서식 묶음은 설치본으로, AI 모델은 모델 묶음으로 배포해요.</p>
    </section>
  );
}
