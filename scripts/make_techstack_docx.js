const fs = require('fs');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType,
  HeadingLevel, AlignmentType, BorderStyle, LevelFormat, Footer, PageNumber,
} = require('docx');

const FONT = { ascii: '맑은 고딕', eastAsia: '맑은 고딕', hAnsi: '맑은 고딕', cs: '맑은 고딕' };
const W = 9638; // A4 본문 폭(여백 2cm) DXA
const BORDER = { style: BorderStyle.SINGLE, size: 4, color: 'A8A8B8' };
const borders = { top: BORDER, bottom: BORDER, left: BORDER, right: BORDER };

const p = (text, opts = {}) => new Paragraph({ spacing: { after: 80 }, ...opts, children: [new TextRun({ text, size: 21, ...(opts.run || {}) })] });
const h1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const h2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const bullet = (t) => new Paragraph({ numbering: { reference: 'b', level: 0 }, spacing: { after: 40 }, children: [new TextRun({ text: t, size: 21 })] });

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
const gap = () => new Paragraph({ spacing: { after: 120 }, children: [] });

const children = [
  new Paragraph({ heading: HeadingLevel.TITLE, children: [new TextRun('징계업무 보조 AI — 기술스택')] }),
  p('기준일 2026-11-30 · 시범 설치본 v0.1.0-pilot.26 · 저장소 stevelee0119/Admin_punishment_AI (브랜치 claude/full-implementation)', { run: { color: '555566' } }),
  p('이 문서는 현재 구현된 프로그램의 구성 요소와 버전을 정리한 것입니다. 버전은 저장소의 잠금 파일·설정 파일(backend/requirements.lock.txt, apps/*/package.json, .github/workflows/ci.yml)을 기준으로 적었습니다. 실제 운영 PC 시험은 아직 하지 않았습니다(9장).'),

  h1('1. 전체 구성'),
  p('인터넷 없이 운영 PC 한 대에서 동작하는 데스크톱 프로그램입니다. 화면(React)은 Electron 창 안에서 실행되고, 업무 처리·암호화 저장·AI 추론은 같은 PC의 로컬 백엔드(Python)가 맡습니다. 두 부분은 127.0.0.1(이 PC 내부) 통신만 사용합니다.'),
  table([2200, 3200, 4238], ['계층', '기술', '역할'], [
    ['화면', 'React 18 · TypeScript 5 · Vite 5', '챗봇 중심 화면, 입력 카드, 문서·유의사항 패널'],
    ['데스크톱 셸', 'Electron 33', '창·보안 격리, OS 파일 대화상자, 한글로 열기, 백엔드 실행 관리'],
    ['중계(bridge)', 'Node.js 모듈(packages/bridge)', '화면 요청을 허용 목록(operations.json)으로 검사해 백엔드로 전달'],
    ['백엔드', 'Python 3.11 · FastAPI · Uvicorn', '사건·단계·규칙·문서·백업·업데이트 API'],
    ['저장소', 'SQLCipher 4.20(sqlcipher3 0.6.5)', '사건 자료 전체 암호화 저장'],
    ['AI', 'Kanana 1.5 2.1B(Q4_K_M) · llama.cpp(llama-cpp-python 0.3.38)', '채팅 답변에서 사건정보 후보 추출(PC 안에서만 실행)'],
    ['문서', 'HWPX(OWPML) 직접 생성·채움', '국방부 훈령 별지 원본 채움, 개발용 예시 양식'],
    ['배포', 'PyInstaller 6.11 · electron-builder 25(NSIS)', 'Windows 설치 파일(모델 포함)'],
  ]),
  gap(),

  h1('2. 화면(프론트엔드)'),
  table([2600, 1700, 5338], ['구성 요소', '버전', '용도'], [
    ['React / React DOM', '18.3', '화면 구성'],
    ['TypeScript', '5.6', '타입 검사'],
    ['Vite', '5.4', '개발 서버·번들 빌드(개발 시 /__bridge 중계 포함)'],
    ['TanStack Query', '5.62', '서버 상태 조회·갱신(사건 데이터는 화면 저장소에 복사하지 않음)'],
    ['React Router', '6.28', '화면 이동(HashRouter)'],
    ['Zustand', '5.0', '화면 상태(서랍 열림 등)만 보관'],
    ['Zod', '3.24', '입력 형식 검사'],
    ['Vitest · Testing Library', '2.1 · 16.1', '화면 단위 시험'],
    ['Playwright', '(환경 제공 버전)', '화면 흐름 시험 3종(1단계, 2~4단계, 5~10단계)'],
  ]),
  p('디자인: 시안의 CSS 토큰을 그대로 옮긴 자체 스타일(app.css). 외부 글꼴·CDN을 쓰지 않습니다.'),

  h1('3. 데스크톱 셸(Electron)'),
  table([3000, 6638], ['항목', '내용'], [
    ['Electron', '33.2(Chromium 기반)'],
    ['보안 설정', 'contextIsolation, sandbox, nodeIntegration 끔, CSP, app:// 자체 프로토콜, 외부 이동·창 열기·권한 요청 차단'],
    ['외부 연결', 'renderer의 외부 네트워크 요청 차단, Chromium 구성요소 업데이트·백그라운드 통신 끔(오프라인 운영)'],
    ['프로세스 연결', '백엔드를 자식 프로세스로 실행, 표준입력으로 1회용 토큰 전달, 127.0.0.1 임의 포트'],
    ['세션', '잠금 해제 세션은 main 프로세스만 보관(화면에 노출 안 함), Windows 잠금·절전 시 자동 잠금'],
    ['파일 선택', 'OS 대화상자로 고른 위치에만 만료형 권한(capability) 발급'],
  ]),

  h1('4. 백엔드'),
  table([2600, 1700, 5338], ['구성 요소', '버전', '용도'], [
    ['Python', '3.11', '실행 환경'],
    ['FastAPI / Starlette', '0.115 / 0.41', 'REST API'],
    ['Uvicorn', '0.32', 'HTTP 서버(127.0.0.1만)'],
    ['Pydantic', '2.10', '데이터 검증'],
    ['sqlcipher3', '0.6.5(SQLCipher 4.20)', '암호화 DB'],
    ['cryptography', '44.0', 'AES-GCM 봉투 암호화, HKDF, Ed25519 서명 검증'],
    ['argon2-cffi', '23.1', '비밀번호 키 유도(Argon2id)'],
    ['defusedxml', '0.7', 'HWPX XML 안전 파싱'],
    ['pypdf', '5.1', '자료 패키지 생성(편람 PDF 텍스트)'],
    ['tzdata', '2026.6', 'Windows 시간대 자료(Asia/Seoul)'],
    ['numpy', '2.4', 'AI 엔진 의존성'],
    ['pytest', '8.3', '백엔드 시험(69건)'],
  ]),
  h2('주요 모듈'),
  bullet('api/app.py — 엔드포인트(멱등성 키·revision 충돌 검사·loopback 호스트 검사)'),
  bullet('services — 사건, 대화, 단계 안내(guide), 유의사항(advice), 표결 집계, 삭제, PC 점검'),
  bullet('rules/engine.py — 규칙 엔진(법무 검토 전 법적 규칙은 “확인 필요”만 반환)'),
  bullet('workflow/transitions.py — 단계 이동·예외 사유 기록'),
  bullet('documents — HWPX 생성·공식 서식 채움·내보내기'),
  bullet('retrieval/knowledge.py — 법령·훈령 원문 검색(SQLite FTS5 trigram)'),
  bullet('backup, updates — 백업·복원·서명 업데이트'),

  h1('5. 저장·보안'),
  table([3000, 6638], ['항목', '내용'], [
    ['DB 암호화', 'SQLCipher 4(raw key). 평문 SQLite로 대체하지 않음'],
    ['키 구조', '256비트 DEK → HKDF로 DB·파일·백업용 하위 키. 비밀번호는 Argon2id로 KEK 유도 후 AES-GCM 봉투. 복구키 별도 봉투(base32+체크섬)'],
    ['파일 보관', '생성 문서 등은 AES-GCM 암호화 blob, 무결성 해시 검사'],
    ['백업', '하루 첫 잠금 해제 시 자동 백업(일상 7개 순환), 수동 백업·내보내기, 다른 PC 복원(journal·안전 백업·원자적 교체)'],
    ['삭제', '종결(보관)과 분리. 미리보기·확인 문구 후 삭제, 과거 백업·내보낸 파일은 유지'],
    ['업데이트', '자료 패키지만 오프라인 업데이트. Ed25519 서명·파일 해시·경로 검사, 적용 전 안전 백업'],
    ['로그', '비밀번호·복구키·사건 본문을 로그나 화면 저장소에 남기지 않음'],
  ]),

  h1('6. AI(LLM)'),
  table([3000, 6638], ['항목', '내용'], [
    ['모델', 'kakaocorp/kanana-1.5-2.1b-instruct-2505, 공식 리비전 7df4bc35… 고정'],
    ['변환', 'llama.cpp 변환기로 GGUF Q4_K_M(약 1.52GB). 저장소에 넣지 않고 CI에서 변환·캐시'],
    ['실행 엔진', 'llama-cpp-python 0.3.38. CPU 변형 엔진(기본·SSE4.2·AVX·AVX2·AVX-512 등)을 설치본에 함께 넣고 실행 PC에서 가장 빠른 것을 자동 선택(GGML_BACKEND_DL, GGML_CPU_ALL_VARIANTS). OpenMP 사용, VC++ 런타임 동봉'],
    ['추출 방식', '질문별 2단계: 1차 규칙 추출 → 2차 Kanana가 원문 구절만 선택(JSON 스키마 제약). 값과 위치는 서버가 계산·검증'],
    ['안전 장치', '후보는 사용자가 확인해야 반영. 원문에 없는 값·질문·가정 문장은 반영하지 않음'],
    ['속도 개선', '질문 지시문 캐시(512MB), 시작 직후 1단계 질문 예열(사용자 요청 우선)'],
    ['평가', '가상 53문장(기대값 107): 규칙+Kanana 재현율 1.000·정밀도 0.982(개선 규칙을 같은 세트로 만들어 낙관적)'],
    ['장애 시', 'AI 실패·시간 초과에도 입력 카드·저장·규칙·문서 초안 기능 유지'],
  ]),

  h1('7. 문서(HWPX)·근거 자료'),
  table([3000, 6638], ['항목', '내용'], [
    ['공식 서식 채움', '국방부 군인·군무원 징계업무처리 훈령 별지 1·5의2·6·6의2·9·16·16의2·17 원본에 값을 채움(머리글 칸 기준, 구조가 다르면 오류로 알림). 법무 검토 전이라 작성 완료는 막음'],
    ['개발용 예시', '공개 원본이 없는 문서(의결요구서·투표용지·승인 건의·입소 의뢰·결과보고 등)는 “개발용 예시 / 공식 서식 아님” 표시'],
    ['근거 자료', '군인사법, 군인 징계령, 같은 시행규칙, 징계업무처리 훈령(3084), 적극행정 소명 지원 지침(2795), 국가공무원 복무·징계 예규(225, 참고), 2022 징계업무편람(참고), 파면·해임 통계(출처 확인 필요). 모두 법무 검토 전 원문'],
    ['한글 호환', '운영 환경 한컴오피스 2018은 HWPX 기본 지원. 실제 열기·인쇄 시험은 미실시'],
  ]),

  h1('8. 빌드·시험·배포'),
  table([3000, 6638], ['항목', '내용'], [
    ['저장소', 'GitHub 비공개 저장소, 모델·실행 자료는 제외(.gitignore)'],
    ['CI', 'GitHub Actions: Linux(백엔드 시험·bridge 시험·웹 빌드), Windows(같은 시험), 모델 변환·캐시, Windows 설치본 빌드'],
    ['설치본 점검(Windows)', '운영 프로필 실행·번들 자료·서식 원본·자동 백업 점검, Kanana 추출, AVX 엔진만 남긴 최소 사양 모의, 기본 엔진만 남긴 로딩 점검'],
    ['배포', '모든 점검 통과 시 GitHub Release(시범판)에 설치 파일과 SHA-256 게시. 코드 서명 없음'],
    ['설치 방식', 'NSIS, 사용자 계정 설치(관리자 권한 불필요), 약 1.6GB'],
  ]),

  h1('9. 실행 환경·사양'),
  table([2400, 7238], ['구분', '내용'], [
    ['운영 환경(사용자 확인)', 'Windows 11 Enterprise 24H2, 한컴오피스 2018'],
    ['최소 사양', 'AVX 지원 CPU(Intel 2세대·2011년 이후) · 4스레드 · 메모리 8GB · 여유 공간 10GB'],
    ['권장 사양', 'AVX2 지원 CPU(Intel 4세대·2013년 이후) · 4코어 · 메모리 16GB'],
    ['속도 기준', '첫 응답 30초 이내, 같은 단계 이후 응답 15초 이내(실측 기반). 최소 미달 PC도 AI는 켜고 안내'],
  ]),
  h2('아직 하지 않은 것(미실시)'),
  bullet('실제 Windows 11 운영 PC 설치·실행, 기관 보안 정책 아래 설치 확인'),
  bullet('한컴오피스 2018에서 채운 서식 열기·편집·인쇄'),
  bullet('운영 PC에서 Kanana 응답 시간 측정(최소·권장 사양 확정)'),
  bullet('법적 규칙 기준 법무 검토(현재 “확인 필요”), 배포용 서명 키 발급, 코드 서명'),
];

const doc = new Document({
  styles: {
    default: { document: { run: { font: FONT, size: 21 } } },
    paragraphStyles: [
      { id: 'Title', name: 'Title', basedOn: 'Normal', run: { font: FONT, size: 40, bold: true, color: '3B2A8C' }, paragraph: { spacing: { before: 0, after: 120 }, keepNext: true } },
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
