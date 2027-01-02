/**
 * 운영자용: 새 판·새 자료를 내는 방법(2026-12-04 사용자 요청: 설정 › 업데이트 아래에 보이기, 2027-01-03 업데이트 서버에 맞춤).
 * 내용은 scripts/update_keys.py·bump_content.py·publish_update.py·sign_update.py와 backend/app/updates의 실제 동작과 같아야 한다.
 * 서버 준비와 문제 해결은 docs/업데이트_서버_안내.md.
 */
const code: React.CSSProperties = {
  display: 'block', whiteSpace: 'pre-wrap', wordBreak: 'break-all', fontFamily: 'Consolas, "D2Coding", monospace', fontSize: 12,
  background: 'var(--bg-2, rgba(0,0,0,.04))', border: '1px solid var(--line, rgba(0,0,0,.1))', borderRadius: 6, padding: '6px 8px', margin: '4px 0',
};
const head: React.CSSProperties = { margin: '10px 0 2px' };
const list: React.CSSProperties = { margin: '2px 0', paddingLeft: 18 };

export function UpdateManual() {
  return (
    <section className="card" aria-labelledby="upm-title" style={{ fontSize: 13, lineHeight: 1.65 }}>
      <b id="upm-title">운영자용 · 새 판과 새 자료를 내는 방법</b>
      <p className="nt">법령이 개정되거나 교재·판례·해석이 바뀌었을 때, 또는 프로그램의 새 판이 나왔을 때 발행 담당 PC에서 하는 일이에요.
        서버에 올리면 각 PC가 하루 안에 스스로 받아요. 명령은 프로그램 소스 폴더(저장소)에서 Python 3로 실행해요.</p>

      <h4 style={head}>1. 서명 키 두 개 만들기 — 처음 한 번</h4>
      <code style={code}>{`python -I scripts/update_keys.py --out D:/secure/da-update-2027.key --key-id prod-2027
python -I scripts/update_keys.py --out E:/spare/da-update-spare.key --key-id spare-2027 --spare`}</code>
      <ul style={list}>
        <li>평소 키와 예비 키예요. 예비 키는 다른 곳에 따로 보관하고, 평소 키가 새어 나갔을 때만 써요.</li>
        <li>암호를 두 번 물어요. 서명할 때마다 이 암호가 필요하고, 잊으면 그 키는 쓸 수 없어요.</li>
        <li>개인키 파일(.key)이 있으면 누구나 새 판을 낼 수 있으니 보안 USB 등에 보관하고, 공유 폴더·메일에 두지 마세요.</li>
        <li>화면에 나온 공개키 두 개를 <code>packages/content/trusted_keys.json</code>에 넣고 설치본을 만들어요. 공개키가 들어간 설치본을 쓰는 PC만 새 판을 받아요.</li>
      </ul>

      <h4 style={head}>2. 자료만 바뀌었을 때</h4>
      <p style={{ margin: 0 }}>바뀐 원문을 <code>packages/content/raw/</code>에 넣고 다시 만든 뒤, 자료 번호를 올리고 서버 폴더를 고쳐요.</p>
      <code style={code}>{`python -I scripts/build_content_package.py
python -I scripts/bump_content.py
python -I scripts/publish_update.py --site D:/da-update --key D:/secure/da-update-2027.key --key-id prod-2027 --content-only`}</code>
      <ul style={list}>
        <li>교재가 바뀌었으면 첫 줄 대신 고친 교재 HWPX 파일 전체로 <code>build_guide_package.py</code>를 실행해요. 문서 이름(<code>--name</code>)은 처음과 같게 둬요.</li>
        <li>자료는 <b>통째로 바뀌어요</b>. 새 자료에 없는 조문·대목은 사용자 PC에서도 지워져요. 바뀐 부분만 따로 보낼 필요가 없어요.</li>
        <li>각 PC는 다음에 잠금을 풀 때 안전 백업을 만든 뒤 바꿔요. 이미 만든 문서와 사건별 수신처는 바뀌지 않아요.</li>
        <li>검색 색인은 PC가 바뀐 대목만 스스로 다시 계산해요. 그동안에도 낱말 검색은 돼요.</li>
      </ul>

      <h4 style={head}>3. 프로그램의 새 판이 나왔을 때</h4>
      <p style={{ margin: 0 }}>설치본 zip을 푼 폴더의 설치 파일을 가리켜요. 바뀐 점은 한 줄에 하나씩 적은 글 파일로 넣으면 사용자 화면에 보여요.</p>
      <code style={code}>{`python -I scripts/publish_update.py --site D:/da-update --key D:/secure/da-update-2027.key --key-id prod-2027 --setup D:/받은폴더/DisciplineAssistant-Setup-v0.1.530-x64.exe --skip-llm --notes 바뀐점.txt`}</code>
      <ul style={list}>
        <li>AI 모델이 바뀐 판이면 <code>--skip-llm</code> 대신 <code>--models C:/ProgramData/DisciplineAssistant/models</code>처럼 새 모델이 있는 폴더를 알려 줘요.</li>
        <li>몇 판을 건너뛴 PC도 바로 이 판이 돼요.</li>
      </ul>

      <h4 style={head}>4. 서버에 올리기</h4>
      <ul style={list}>
        <li>명령이 마지막에 보여 주는 차례대로 올려요. <b>latest.json은 맨 마지막</b>에 올려요. 먼저 올리면 아직 없는 파일을 받으려다 실패해요(한 시간 뒤 다시 받음).</li>
        <li>올린 뒤 시험 PC의 위 <b>[지금 확인]</b>으로 받아지는지 봐요. 서버 폴더 사본은 다음에도 쓰니 지우지 마세요.</li>
        <li>잘못된 판을 올렸으면 <code>--withdraw 0.1.529</code>처럼 서버에 남은 앞 판을 가리키게 하고 latest.json을 다시 올려요. 아직 설치하지 않은 PC는 설치하지 않아요. 이미 설치한 PC는 번호를 올린 고친 판으로 바로잡아요.</li>
      </ul>

      <h4 style={head}>서버를 쓸 수 없는 PC</h4>
      <code style={code}>python -I scripts/sign_update.py --bundle --key D:/secure/da-update-2027.key --key-id prod-2027 --out 자료-2027.110.1.daup</code>
      <p style={{ margin: 0 }}>만든 파일을 옮겨 위 <b>[파일 선택]</b>으로 적용해요. 프로그램은 설치본으로 다시 설치해요.</p>

      <h4 style={head}>파일이 거절될 때</h4>
      <ul style={list}>
        <li>‘신뢰하는 서명 키로 서명된 패키지가 아닙니다’ — 그 PC의 설치본에 이 공개키가 없어요(1번 확인).</li>
        <li>‘서명 검증에 실패했습니다’ — 서명 뒤 파일이 바뀌었거나 다른 키로 서명했어요. 다시 만들어요.</li>
        <li>‘이미 같은 버전 이상이 설치되어 있습니다’ — 자료 번호를 올려요(<code>bump_content.py</code>).</li>
      </ul>
    </section>
  );
}
