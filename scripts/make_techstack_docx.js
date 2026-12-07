// 기술스택 문서(docx) 생성. 사용: NODE_PATH=<docx 모듈 위치> node scripts/make_techstack_docx.js docs/기술스택.docx
// 내용은 현재 코드·잠금 파일(backend/requirements.lock.txt, apps/*/package.json·package-lock.json, .github/workflows/ci.yml)과
// 시험표(release/시험표_C-E.md)를 기준으로 적는다. 실행하지 않은 시험은 '미실시'로 적는다.
const fs = require('fs');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType,
  HeadingLevel, AlignmentType, BorderStyle, LevelFormat, Footer, PageNumber,
} = require('docx');

const FONT = { ascii: '맑은 고딕', eastAsia: '맑은 고딕', hAnsi: '맑은 고딕', cs: '맑은 고딕' };
const W = 9638; // A4 본문 폭(여백 2cm), DXA
const LINE = { style: BorderStyle.SINGLE, size: 4, color: 'A8A8B8' };
const borders = { top: LINE, bottom: LINE, left: LINE, right: LINE };

const p = (text, run = {}) => new Paragraph({ spacing: { after: 80 }, children: [new TextRun({ text, size: 21, ...run })] });
const h1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const h2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const li = (t) => new Paragraph({ numbering: { reference: 'b', level: 0 }, spacing: { after: 40 }, children: [new TextRun({ text: t, size: 21 })] });
const gap = () => new Paragraph({ spacing: { after: 100 }, children: [] });

function table(widths, header, rows) {
  const cell = (text, w, head) => new TableCell({
    width: { size: w, type: WidthType.DXA }, borders,
    shading: head ? { type: ShadingType.CLEAR, color: 'auto', fill: 'E8E4F7' } : undefined,
    margins: { top: 60, bottom: 60, left: 90, right: 90 },
    children: String(text).split('\n').map((line) => new Paragraph({ children: [new TextRun({ text: line, size: 19, bold: !!head })] })),
  });
  return new Table({
    width: { size: W, type: WidthType.DXA }, columnWidths: widths,
    rows: [new TableRow({ tableHeader: true, children: header.map((h, i) => cell(h, widths[i], true)) }),
      ...rows.map((r) => new TableRow({ children: r.map((c, i) => cell(c, widths[i], false)) }))],
  });
}

const children = [
  new Paragraph({ heading: HeadingLevel.TITLE, children: [new TextRun('징계업무 보조 AI 기술스택')] }),
  p('기준일 2026-11-30 · 저장소 stevelee0119/Admin_punishment_AI(브랜치 claude/full-implementation) · 재설계(1~4단계 대화화)와 계획 1~5 반영', { color: '555566' }),
  p('현재 구현된 프로그램의 구성 요소·버전·동작 방식을 정리한 문서입니다. 버전은 잠금 파일과 설정 파일 기준입니다. 실제 운영 PC(Windows 11·한글 2018) 시험은 아직 하지 않았습니다(12장).'),

  h1('1. 전체 구성'),
  p('인터넷 없이 PC 한 대에서 동작하는 데스크톱 프로그램입니다. 화면(React)은 Electron 창 안에서 실행되고, 업무 처리·암호화 저장·AI 추론은 같은 PC의 로컬 백엔드(Python)가 맡습니다. 둘은 이 PC 내부 주소(127.0.0.1)로만 통신합니다.'),
  table([1900, 3500, 4238], ['계층', '기술', '역할'], [
    ['화면', 'React 19 · TypeScript 7 · Vite 8', '가운데 대화, 오른쪽 공식 서식 초안·할 일·근거'],
    ['데스크톱 셸', 'Electron 45.6.1(Chromium 156, Node 24)', '창·보안 격리, 파일 대화상자, 한글로 열기, 백엔드 실행 관리'],
    ['중계(bridge)', 'Node.js 모듈(packages/bridge)', '화면 요청을 허용 작업 목록(operations.json)으로 검사해 백엔드에 전달'],
    ['백엔드', 'Python 3.11 · FastAPI · Uvicorn', '사건·대화·단계·규칙·문서·백업·업데이트 API'],
    ['대화 엔진', 'Python 규칙 엔진(app/dialogue)', '1~4단계 질문 계획, 답 바로 반영·고치기·되돌리기'],
    ['근거 검색', 'SQLite FTS5 trigram + 띄어쓰기 무시 색인', '법령·훈령 원문 검색, 질문별 근거 조문'],
    ['AI', 'Kanana 1.5 2.1B(Q4_K_M) · llama.cpp', '정보 추출 보조, 근거 원문에서 답하는 문장 고르기'],
    ['저장소', 'SQLCipher 4.20(sqlcipher3 0.6.5)', '사건 자료 전체 암호화 저장'],
    ['문서', 'HWPX(OWPML) 직접 채움·직접 그리기', '국방부 훈령 별지 원본 채움, 화면에 서식 그대로 표시'],
    ['배포', 'PyInstaller 6.11 · electron-builder 26(NSIS)', 'Windows 설치 파일(모델 포함), 서명 반입 목록'],
  ]),

  h1('2. 화면(프론트엔드)'),
  table([2700, 1500, 5438], ['구성 요소', '버전', '용도'], [
    ['React / React DOM', '18.3', '화면 구성'],
    ['TypeScript', '5.6', '타입 검사'],
    ['Vite', '5.4', '개발 서버·빌드(빌드 도구라 설치본에는 결과물만 들어감)'],
    ['TanStack Query', '5.62', '서버 상태 조회·갱신. 사건 데이터를 화면 저장소에 따로 보관하지 않음'],
    ['React Router', '6.28', '화면 이동(HashRouter)'],
    ['Zustand', '5.0', '화면 상태(패널 열림 등)만 보관'],
    ['Zod', '3.24', '입력 형식 검사'],
    ['Vitest', '2.1', '화면 단위 시험(대화 메시지 처리 6건)'],
    ['Playwright', '개발 환경 제공 버전', '화면 흐름 시험 3종: 1~4단계 대화, 서식 그리기, 5~10단계'],
  ]),
  h2('주요 화면'),
  li('1~4단계: 대화 화면(시작 안내 → 질문 → 답 → “반영했어요”와 되돌리기 → 유의사항 → 단계 마무리와 다음 단계로). 입력창 안내 문구는 지금 질문의 예시로 바뀜'),
  li('5~10단계: 단계별 질문과 입력 카드(재설계 전 방식, 대화화 진행 예정)'),
  li('오른쪽 패널: 문서 초안(공식 서식을 원본 배치대로 그림, 바뀐 글자 잠시 강조) · 할 일(단계 체크리스트·변경 이력) · 근거(유의사항의 조문 원문)'),
  li('규정 질문 답변: 근거 조문 원문을 보여 주고, AI가 고른 답 문장을 원문 그대로 강조'),
  li('작성자·징계권자 정보: 최초 설정과 설정 화면에서 입력, 초안의 ‘작성자 고치기’로 사건별 변경'),

  h1('3. 데스크톱 셸(Electron)'),
  table([2400, 7238], ['항목', '내용'], [
    ['버전', 'Electron 45.6.1(Chromium 156.0.8078.129, Node 24.23.0). 지원 종료된 33(2025-04-28)에서 2026-11-30 상향, 2026-12-07 패치 상향. 45 지원 종료 예정 2027-04-27'],
    ['보안 설정', 'contextIsolation·sandbox 켬, nodeIntegration 끔, CSP, app:// 자체 프로토콜, 외부 이동·새 창·권한 요청 차단'],
    ['외부 연결', '화면의 외부 네트워크 요청 차단, Chromium 구성요소 업데이트·백그라운드 통신 끔'],
    ['app:// 처리', 'protocol.handle에서 번들 파일을 직접 읽어 제공(경로 이탈 차단, CSP·nosniff 머리글)'],
    ['백엔드 연결', '백엔드를 자식 프로세스로 실행, 표준입력으로 1회용 토큰 전달, 127.0.0.1 임의 포트'],
    ['세션', '잠금 해제 세션은 main 프로세스만 보관. Windows 잠금·절전 시 자동 잠금'],
    ['실행 점검', 'DA_SMOKE=1: 창·preload·CSP·백엔드 연결을 확인하고 결과 한 줄을 남긴 뒤 종료. Windows CI가 패키지된 exe로 매 빌드 실행'],
  ]),

  h1('4. 백엔드'),
  table([2700, 1700, 5238], ['구성 요소', '버전', '용도'], [
    ['Python', '3.11', '실행 환경'],
    ['FastAPI / Starlette', '0.115.5 / 0.41.3', 'REST API'],
    ['Uvicorn', '0.32.1', 'HTTP 서버(127.0.0.1만)'],
    ['Pydantic', '2.10.3', '데이터 검증'],
    ['sqlcipher3', '0.6.5(SQLCipher 4.20)', '암호화 DB'],
    ['cryptography', '44.0.0', 'AES-GCM 봉투 암호화, HKDF, Ed25519 서명·검증'],
    ['argon2-cffi', '23.1.0', '비밀번호 키 유도(Argon2id)'],
    ['defusedxml', '0.7.1', 'HWPX XML 안전 파싱'],
    ['pypdf', '5.1.0', '자료 패키지 생성(PDF 텍스트)'],
    ['tzdata', '2026.6', 'Windows 시간대 자료'],
    ['llama-cpp-python', '0.3.38', 'Kanana CPU 추론'],
    ['numpy', '2.4.6', 'AI 엔진 의존성'],
    ['pytest', '8.3.4', '백엔드 시험(219건)'],
  ]),
  h2('주요 모듈'),
  li('api/app.py — 엔드포인트. 변경 요청은 Idempotency-Key, 사건 변경은 expected_revision 필수, loopback 호스트 검사'),
  li('dialogue — 1~4단계 대화 엔진(plan 질문 계획, apply 바로 반영·되돌리기, when 일시, concrete 구체화, charges 징계건명 추천, qa 근거 문장 고르기, copy 말투)'),
  li('services — 사건·변경 이력, 단계 안내, 유의사항, 혐의사실 문안, 대화(5~10단계), 표결 집계, 삭제, PC 점검'),
  li('rules/engine.py — 규칙 엔진. 법무 검토를 마치지 않은 법적 규칙은 “확인 필요”만 반환'),
  li('workflow/transitions.py — 단계 이동·예외 사유 기록'),
  li('documents — 공식 서식 채움(official), 배치 추출(layout), 내보내기'),
  li('retrieval — knowledge(조문·별지 번호 직행, trigram, 띄어쓰기 무시), answer(질문별 근거 조문·항 발췌, 시행일 필터), terms(구법 용어 안내)'),
  li('backup, updates — 백업·복원, 서명 검증 자료 업데이트'),

  h1('5. 대화 엔진(1~4단계)'),
  table([2400, 7238], ['항목', '내용'], [
    ['질문 방식', '빈 정보만 한 번에 하나씩 묻는다. 한 문장에 여러 정보가 있으면 함께 반영하고, 이미 받은 정보는 다시 묻지 않음'],
    ['반영 규칙', '답에서 읽은 값은 확인 없이 바로 반영하고 “반영했어요”로 한 줄 표시. 다시 말하거나 “X 아니고 Y”로 고치면 새 값으로 고침. 모든 변경은 이전 값과 함께 이력에 남음'],
    ['되돌리기', '답 단위 되돌리기 버튼, “취소해 주세요”로 말로 되돌리기. 뒤에 내용이 더 쌓인 행위는 조용히 지우지 않고 거절'],
    ['일시', '연도·월·일·시간까지 묻고 연도를 추정하지 않음. 시간을 모르면 ‘시간불상’'],
    ['구체화', '‘폭언’ 같은 평가 표현은 실제 말·행동을 다시 물음(기재례 수준)'],
    ['문안', '사실 요소로 기재례 형식 혐의사실 문장을 자동 작성. 의무 근거는 사용자가 말한 문장만 사용(조문을 만들지 않음)'],
    ['질문·요청', '질문 문장은 사건 정보로 저장하지 않음. 절차 질문은 할 일 안내, 규정 질문은 근거 답변(6장), “지금까지 정리한 내용 보여 줘”는 기록 정리표'],
    ['말투', '따뜻하고 친절한 상담 말투, 군대식 표현 금지(문구 검사 lint)'],
  ]),

  h1('6. AI(Kanana)와 근거 질의응답'),
  table([2400, 7238], ['항목', '내용'], [
    ['모델', 'kakaocorp/kanana-1.5-2.1b-instruct-2505, 공식 리비전 7df4bc35… 고정. GGUF Q4_K_M(약 1.52GB), 입력 한도 2,048토큰'],
    ['실행 엔진', 'llama-cpp-python 0.3.38. CPU 명령어 수준별 엔진(기본·SSE4.2·AVX·AVX2·AVX-512 등)을 함께 넣고 실행 PC에서 가장 빠른 것을 자동 선택. 지시문 캐시(512MB), 시작 직후 예열'],
    ['정보 추출', '1차 규칙 추출 → 2차 Kanana가 원문 구절만 선택(JSON 스키마 제약). 값과 위치는 서버가 계산·검증. 원문에 없는 값은 거절'],
    ['근거 질의응답(RAG)', '① 질문 낱말로 법령·훈령(군인 장) 조문 상위 3개 검색, 시행 중인 판만, 관련 항 발췌 ② 원문 즉시 표시 ③ Kanana가 답하는 문장 번호만 고름(최대 3개) ④ 서버가 번호 검증 ⑤ 원문 그대로 강조'],
    ['바꿔 쓰지 않는 이유', '쉬운 말 요약을 실측해 보니 15건 중 4건이 뜻이 바뀌거나 요건을 빠뜨려(규칙 검사로 못 잡음) 원문 강조형으로 결정(사용자 결정 2026-11-30)'],
    ['보호', '사건 사실은 모델 입력에 넣지 않음(질문 속 성명은 가림). 입력이 한도를 넘으면 뒤쪽 발췌부터 줄임. 근거가 없거나 관련성이 낮으면 답 보류'],
    ['장애 시', 'AI가 없거나 실패해도 대화 반영·저장·규칙·서식 초안·근거 원문 표시는 그대로 동작'],
  ]),
  h2('실측(개발 컨테이너 4코어, 가상 자료)'),
  li('정보 추출 정밀도 0.975(가상 53문장, 규칙)'),
  li('근거 검색: 질문 15개 상위 3개 적중 15/15, 검색 평가 세트 재현율 1.0'),
  li('근거 문장 고르기: 핵심 내용 포함 14/15, 평균 15.9초·최대 25.2초, 입력 약 745토큰'),
  li('Windows CI(2코어·8GB) 정보 추출: 첫 질문 약 13초, 이후 3~6초'),

  h1('7. 근거 자료와 검색'),
  table([2400, 7238], ['항목', '내용'], [
    ['수록 자료', '군인사법, 군인 징계령, 같은 시행규칙, 국방부 군인·군무원 징계업무처리 훈령(3084), 적극행정 소명 지원 지침(2795), 공무원 복무·징계 예규 225(참고), 2022 징계업무편람(참고), 파면·해임 통계(사용자 제공). 모두 법무 검토 전 원문'],
    ['검색', '조문·별지 번호 직행, FTS5 trigram(3글자 이상), 2글자 이하 정확 포함 검색, 띄어쓰기 무시 색인. 순위: 번호 직행 > 띄어쓰기 무시 구문 > 낱말 포함'],
    ['구법 용어', '영창→군기교육, 휴가제한→휴가단축(2020. 8. 5. 시행 개정 군인사법). 법무 검토 전이라 검색어를 바꾸지 않고 안내만'],
    ['자료 업데이트', 'Ed25519 서명 자료 패키지(.daup)로 오프라인 반입'],
  ]),

  h1('8. 문서(HWPX)'),
  table([2400, 7238], ['항목', '내용'], [
    ['공식 서식 채움', '징계업무처리 훈령 별지 제1·2·4·5·5의2·6·6의2·9·16·16의2·17호 원본에 값을 채움(머리글 칸 기준, 구조가 다르면 오류로 알림). 법무 검토 전이라 작성 완료는 막음'],
    ['화면 초안', 'HWPX의 글꼴·크기·칸 너비·줄 간격을 읽어 화면에서 서식 그대로 그림. 붙임 「징계혐의사실」은 1단계부터 기재례 문장으로 표시'],
    ['양식 원칙', '공식 별지에 없는 양식은 만들지 않음. 진술서·상벌발췌확인서(육군 규정)는 양식을 받은 뒤 추가, D32 불요구 사유서는 원본 서식 확보 전까지 제외'],
    ['한글 호환', '한컴오피스 2018에서 열기·인쇄 시험은 미실시'],
  ]),

  h1('9. 저장·보안'),
  table([2400, 7238], ['항목', '내용'], [
    ['DB 암호화', 'SQLCipher 4(raw key). 평문 SQLite로 대체하지 않음'],
    ['키 구조', '256비트 데이터 키 → HKDF로 DB·파일·백업용 하위 키. 비밀번호(Argon2id)·복구키로 각각 봉투 암호화(AES-GCM)'],
    ['파일 보관', '생성 문서 등은 AES-GCM 암호화 파일, 무결성 해시 검사'],
    ['백업', '하루 첫 잠금 해제 시 자동 백업(7개 순환), 수동 백업·내보내기, 다른 PC 복원'],
    ['변경 이력', '대화로 반영한 값은 이전 값과 함께 이력에 남고, 답 단위로 되돌릴 수 있음'],
    ['로그', '비밀번호·복구키·사건 본문을 로그나 화면 저장소에 남기지 않음'],
  ]),

  h1('10. 빌드·시험·배포'),
  table([2400, 7238], ['항목', '내용'], [
    ['CI', 'GitHub Actions: Linux·Windows 시험(백엔드·bridge·웹 빌드), 모델 변환·캐시, Windows 설치본 빌드'],
    ['설치본 점검', '패키지된 백엔드 운영 프로필 실행, Kanana 추출, AVX 엔진만 남긴 최소 사양 모의, 패키지된 Electron 실행 점검(DA_SMOKE)'],
    ['배포', '커밋 메시지에 [release]가 있으면 GitHub Release(시범판)에 설치 파일·SHA-256·서명 전 반입 목록 게시. 코드 서명 없음'],
    ['반입 정책', '분기 정기 + 긴급 수시 반입. 지원 중인 Electron 메이저를 6개월 넘게 벗어나지 않음. Ed25519 서명 반입 목록(scripts/release_manifest.py·verify_release.py). docs/배포_반입_정책.md'],
    ['설치 방식', 'NSIS, 사용자 계정 설치(관리자 권한 불필요), 모델 포함 약 1.6GB'],
  ]),
  h2('시험'),
  li('백엔드 219건, 웹 단위 6건, bridge 4건, 데스크톱 설정 2건'),
  li('화면 흐름 3종(1~4단계 대화·서식 그리기·5~10단계), 평가 스크립트 3종(정보 추출·근거 검색·근거 질의응답)'),

  h1('11. 실행 환경·사양'),
  table([2400, 7238], ['구분', '내용'], [
    ['운영 환경(사용자 확인)', 'Windows 11 Enterprise 24H2, 한컴오피스 2018'],
    ['최소 사양', 'AVX 지원 CPU · 4스레드 · 메모리 8GB'],
    ['권장 사양', 'AVX2 지원 CPU · 4코어 · 메모리 16GB'],
    ['속도 기준', '첫 응답 30초 이내, 이후 15초 이내. 최소 사양 미달 PC도 AI는 켜고 안내'],
  ]),

  h1('12. 현재 상태와 미실시'),
  li('완료: 1~4단계 대화 화면, 공식 서식 직접 그리기, 근거 질의응답, 검색 보완, Electron 45 상향, 반입 정책'),
  li('진행 예정: 5~10단계 대화 대본·대화 화면'),
  li('미실시: 실제 Windows 11 운영 PC 설치·실행, 한컴오피스 2018 열기·인쇄, 운영 PC 응답 시간, 오프라인 PC에서 외부 접속 시도 없음 확인'),
  li('개발 환경 밖: 법적 규칙 법무 검토(현재 “확인 필요”), 배포용 서명 키 발급, 기관 코드 서명 인증서'),
];

const doc = new Document({
  styles: {
    default: { document: { run: { font: FONT, size: 21 } } },
    paragraphStyles: [
      { id: 'Title', name: 'Title', basedOn: 'Normal', run: { font: FONT, size: 40, bold: true, color: '3B2A8C' }, paragraph: { spacing: { after: 120 }, keepNext: true } },
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 28, bold: true, color: '3B2A8C' }, paragraph: { spacing: { before: 300, after: 120 }, keepNext: true, outlineLevel: 0 } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 23, bold: true }, paragraph: { spacing: { before: 180, after: 80 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: { config: [{ reference: 'b', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 400, hanging: 240 } } } }] }] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: ['징계업무 보조 AI 기술스택 · ', PageNumber.CURRENT], size: 16, color: '777788' })] })] }) },
    children,
  }],
});

Packer.toBuffer(doc).then((b) => { fs.writeFileSync(process.argv[2], b); console.log('written', b.length); });
