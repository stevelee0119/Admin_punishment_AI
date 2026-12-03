# 징계업무 보조 AI — PRD 및 상세설계 v5.0

- 작성일: 2026-11-28
- 구현 도구: Claude Code. 이 문서는 구현 입력이며 앱 구현·법무 검토·현장 검증 완료를 뜻하지 않는다.
- 대상: Windows 11 단일 PC에서 사용하는 육군 병 신규 사건의 오프라인 문서 초안·절차 안내 프로그램.
- 기준: 기존 PRD v4.0, 개발계획 v1.0, 설계결정 및 보완계획, 이후 사용자 확정 사항, 첨부된 보라색 챗봇 화면 시안, 사용자 제공 「261118 징계업무보조 에이전트 기능 기술서 의견v1」. 의견서가 전제로 한 원 상세 기술서는 미확보이며 그 내용을 추정하지 않는다.
- 우선순위: 이후 명시적 사용자 결정 > 본 상세설계 > 개발계획 v1.0 > 기존 PRD v4.0. 기존 문서의 모순된 요구를 되살리지 않는다.
- 상태 구분: **확정 요구**는 사용자 결정, **구현 기본값**은 이 설계에서 선택한 방법, **검증 대기**는 실제 시험·공식 자료 검토가 필요한 항목이다. 구현 기본값은 기술 검증 결과를 ADR에 남겨 변경할 수 있으나 확정 요구는 변경하지 않는다.

## 1. 제품 목적과 성공 기준

### 1.1 제품 정의

담당자가 채팅과 간단한 입력 카드로 사건정보를 정리하면, 프로그램이 누락 항목·절차상 확인 사항·관련 근거를 안내하고 HWPX 문서 초안을 생성한다. 사용자는 생성한 파일을 설치된 한컴 한글에서 편집한다. 개인별 업무 수행을 감시·평가하는 시스템이 아니다.

핵심 여정은 `공용 비밀번호 로그인 → 새 사건 → 단계별 질문 → 정보 확인 → 누락 보완 → 초안 생성 → HWPX 저장·한글 열기 → 다음 단계 → 결과 정리`다. 사건 등록은 임시저장부터 가능하며 법정 서류의 접수나 공식 번호 부여를 수행하지 않는다.

### 1.2 첫 버전 범위

| ID | 확정 요구 |
|---|---|
| REQ-01 | 육군 병 신규 사건만 1단계에서 생성. 앱에 이미 저장된 사건은 해당 단계부터 재개 |
| REQ-02 | Windows 11, 한 PC, 인터넷 차단, 한컴 한글 설치 환경. 외부 서버 불필요 |
| REQ-03 | 공용 비밀번호로 사용하고 담당자 변경 시 기존 자료·계정을 그대로 사용 |
| REQ-04 | 중앙 챗봇 + 상단 10단계 + 우측 문서·체크리스트·근거 탭 |
| REQ-05 | 채팅·폼 직접 입력. AI 추출 후보는 사용자 확인 후에만 확정 데이터에 반영 |
| REQ-06 | 누락이 있어도 초안·임시저장 허용. 해당 문서 필수값이 빠지면 작성 완료 제한 |
| REQ-07 | 명확한 절차 필수 요건 미충족은 관련 단계의 완료·진행을 기본 제한. 사유 입력 후 예외 진행 허용 |
| REQ-08 | 불명확한 해석·미검증 규칙은 확인 필요. 충족·위법으로 단정하지 않음 |
| REQ-09 | HWPX 생성 및 외부 한글 편집. 재생성은 새 버전. 외부 편집 내용 자동 반영 없음 |
| REQ-10 | 자동 암호화 백업 및 수동 내보내기·복원, 공용 비밀번호 변경과 오프라인 복구키 |
| REQ-11 | 지정 Kanana 소형 모델을 로컬 CPU에서 검증. AI 장애에도 직접 입력·규칙·템플릿 유지 |
| REQ-12 | 법무 담당자에게 규칙을 검토받을 수 있고 개발 중 실제 내부망 PC에서 시험 가능 |

### 1.3 명시적 제외

간부·군무원 사건, 외부 진행 사건의 중간 단계 시작, 기존 사건 파일·증빙 업로드, OCR, 외부 편집본 재입력·비교, 앱 내부 워드프로세서, HWP/DOCX 직접 생성, 개인별 계정·평가·보완 책임자 추적, 다중 PC 공동 편집, 사건 자동 병합, 자동 징계 여부·양정 결정, 외부 시스템 송부·온나라 상신·자동 이메일, 앱 내 모델 학습은 제외한다.

법령·서식의 개발용 패키지 제작 및 설치, 앱 자체 백업 복원은 사건 문서 업로드와 다르다. 자료 목록에는 사용자가 설명을 직접 입력하되 원본 파일이나 파일 경로를 받지 않는다.

### 1.4 성공 기준

- 가상 신규 사건으로 1~10단계를 정상·누락·정정·예외 경로에서 끝까지 재현한다.
- 사용자 확인 전 AI 후보가 사건 데이터·계산·초안에 섞이지 않는다. 관련자 추천은 입력된 사람과 사실에서만 생성하며 조사결과를 분석하지 않는다.
- 필수 누락 문서는 예외 진행 후에도 작성 완료로 바뀌지 않는다.
- 검토되지 않은 법적 기준을 확정적 자동 판단으로 표시하지 않는다.
- 인터넷 차단 상태의 최초 설치부터 한글 편집, 재실행, 백업 복원까지 성공한다.
- 원문이 없는 답변, 근거 없는 사실 추가, 기존 생성본 덮어쓰기를 인수 평가에서 허용하지 않는다.

## 2. 제품 정책과 용어

### 2.1 서로 분리할 세 가지 상태

| 구분 | 의미 | 자동으로 의미하지 않는 것 |
|---|---|---|
| 문서 작성 완료 | 특정 생성 버전의 입력 필수값 충족 및 사용자 초안 확인 | 결재·서명·승인·교부·외부 편집본 검증 |
| 단계 진행 | 다음 작성·안내 화면으로 이동 | 실제 절차가 적법하게 모두 수행됨 |
| 실제 사건 이벤트 | 사용자가 입력한 도달·회신 등 사실 | 프로그램이 원본 증빙을 확인함 |

각 화면에 필요한 곳에서 이 의미를 짧게 안내한다. 완료한 단계라도 미완성 문서나 남은 절차가 존재할 수 있다. 진행률은 `현재 안내 단계 N/10`으로 표시하고 법적 업무 완료율로 표현하지 않는다.

### 2.2 완료와 예외 정책

| 상황 | 초안 생성·저장 | 해당 문서 작성 완료 | 다음 단계 |
|---|---|---|---|
| 문서 필수값 누락·미확인 | 가능, 누락 표시 | 불가 | 단계 조건을 별도로 평가 |
| 선택값 공란·확인된 해당 없음 | 가능 | 다른 필수조건 충족 시 가능 | 별도 평가 |
| 검토된 절차 필수조건 미충족 | 가능 | 문서 필수값 기준 | 기본 제한, 사유 입력 후 예외 가능 |
| 해석·적용 근거 확인 필요 | 가능 | 문서 필수값 기준 | 경고와 확인 필요 상태를 보존하여 진행 가능 |
| 데이터 형식 오류·저장 실패·오래된 화면 | 유효한 임시 입력만 저장 | 불가 | 재입력·재시도 필요, 예외 사유로 우회하지 않음 |
| 모델 실패 | 수동 입력·정형 템플릿 가능 | 일반 규칙과 동일 | 일반 규칙과 동일 |

예외는 업무 절차상의 제한에 적용된다. 손상된 파일·암호 실패·지원하지 않는 신분·잘못된 요청을 우회하는 기능이 아니다. 예외 사유로 필수 문서값을 채운 것으로 간주하거나, 기존 미충족을 충족으로 바꾸지 않는다. 사유 입력에 별도 승인자·담당자 평가·증빙 제출을 요구하지 않는다.

### 2.3 공통 입력 원칙

- `없음`, `해당 없음`, `미확인`, `아직 입력하지 않음`을 분리한다. 체크박스 기본값으로 사실을 확정하지 않는다.
- 날짜는 `YYYY-MM-DD`, 일시는 오프셋을 포함한 ISO 8601로 저장한다. 업무 달력은 Asia/Seoul, 시스템 기록은 UTC다.
- 행위일이 불명확하면 원문과 날짜 정밀도(`exact/range/unknown`)를 보존하고 임의 일자를 생성하지 않는다.
- 이름·소속·계급·행위는 사용자 확인 사실이다. 법적 평가·관할·시효는 별도 규칙 결과다.
- 공식 징계번호는 사용자가 부여기관과 함께 입력한다. 앱은 UUID와 내부 관리번호만 생성한다.
- 부대 설정을 수정해도 기존 사건에 자동 전파하지 않는다. 사건별 설정 스냅샷을 갱신하려면 변경 전후를 확인한다.

## 3. 프론트엔드 상세설계

### 3.1 화면 목록과 경로

경로는 로컬 React Router 경로이며 외부 웹 주소가 아니다.

| 화면 | 경로 | 핵심 기능 |
|---|---|---|
| 최초 설정 | `/setup` | 비밀번호·복구키·부대 기본정보·모델/한글 환경 확인 |
| 로그인 | `/unlock` | 공용 비밀번호, 복구키 재설정 진입 |
| 시작 안내 | `/home` | 로그인 후 엠블럼·사용 유의사항·새 사건/저장 사건 버튼, 사건 명단 자동 노출 없음 |
| 사건 목록 | `/cases` | 검색, 상태 필터, 새 사건, 저장 사건 재개 |
| 사건 작업 | `/cases/:caseId/steps/:step` | 10단계 챗봇 워크스페이스 |
| 기한·확인사항 | `/reminders` | 사건별 기한·필요 서류·회신 안내, 개인 평가·집행 추적 없음 |
| 법령·서식 | `/knowledge` | 원문·조문·서식 목록, 버전·검토 상태 |
| 설정 | `/settings` | 부대 정보, AI 모드, 한글 열기, 백업·복원·업데이트, 비밀번호 |
| 도움말 | `/help` | 초안/완료/예외 의미, 오프라인 사용법, 지원 정보 |

로그인 후 기본 화면은 `/home`이다. 사용권이 확인된 육군/스마트부대 엠블럼 또는 중립 아이콘, 개인정보 취급 유의, 최종 판단은 사용자 책임이라는 간단한 안내 박스를 표시한다. 부대 로고가 없으면 외부에서 자동 다운로드하지 않는다.

신규 사건 버튼은 서버에서 임시 사건을 즉시 생성한다. 이름이 없으면 `새 사건 · 내부번호`로 표시한다. 재클릭 방지와 중복 요청 처리를 적용한다. 이름이 없다고 임시 저장을 막지 않는다.

### 3.2 시안 대응 레이아웃

1280×720 기준 좌측 208px, 본문 여백 16px, 헤더 48px, 단계바 약 84px. 본문은 중앙 채팅과 우측 패널을 약 58:42로 배치한다. 콘텐츠 높이는 창에 맞추고 채팅·우측 목록은 각각 스크롤한다. 최소 지원 창은 1024×680이며 Windows 125/150% 배율을 검증한다.

- 1200px 이상: 좌측 전체 메뉴, 중앙 채팅, 우측 패널 고정.
- 1024~1199px: 좌측 64px 아이콘 메뉴, 우측 340px 내외. 라벨은 툴팁·접근성 이름 제공.
- 실제 CSS 가용 폭 1024px 미만: 우측 패널을 `문서·점검` 버튼으로 여는 서랍으로 전환. 확대 배율에서도 가로 잘림을 방지한다.
- 상단 단계바는 좁으면 가로 스크롤하며 현재 단계를 자동 노출한다. 미래 단계는 내용 미리보기만 제공하고 바로 진입하지 않는다.
- 시안의 군인 배경·로봇은 선택적 장식이다. 오프라인 제공 가능한 자체 제작 또는 사용권 확인 자산을 사용한다. 장식을 위해 개발을 지연하지 않는다.

| 요소 | 디자인 기본값 |
|---|---|
| 브랜드/강조 | `#6D28D9`, 선택 배경 `#EDE9FE` |
| 사이드바 | `#24164F`, 본문 배경 `#F7F5FC`, 카드 `#FFFFFF` |
| 본문/보조 글자 | `#202331` / `#606477` |
| 성공/주의/오류 | `#166534` / `#92400E` / `#B91C1C`, 아이콘+문구 병기 |
| 글꼴 | Windows 설치 글꼴 `Malgun Gothic`, system-ui. 외부 웹폰트 요청 없음 |
| 글자/조작 | 기본 15px, 줄간격 1.6, 입력·주요 버튼 높이 40~44px |
| 카드/버튼 | 카드 반경 14px, 버튼 10px, 보라색 그라데이션은 주요 CTA에 제한 |

시안에서 바뀌는 부분: `오늘 할 일`은 `기한·확인사항`, `담당자 프로필`은 `업무용 계정/설정`, 3단계는 `조사와 자료 수집`, 입력창 `+`는 첨부 대신 `입력 도구`로 바꾼다. Word 아이콘 대신 `HWPX` 표식을 사용한다. `번호를 부여해 주세요`는 `사건정보를 저장할게요`로 바꾼다.

### 3.3 컴포넌트와 책임

| 컴포넌트 | 책임 |
|---|---|
| `AppShell / Sidebar / CaseHeader` | 탐색, 사건명·상태, 로그인 잠금 |
| `StepProgress` | 현재·이전·미래 단계 표시, 재검토 배지 |
| `ChatTimeline / ChatComposer` | 대화 표시·전송·취소, 로컬 임시 입력 복원 |
| `StepIntro / GuidedQuestion` | 단계 설명, 한 번에 하나의 주 질문, 건너뛸 수 있는 보조 질문 |
| `InlineForm` | 날짜·선택·표·숫자·텍스트 입력, 필드 오류 연결 |
| `CandidateReviewCard` | AI 추출값·이전 값·출처 문장, 선택 확인·수정·거절 |
| `RuleSummaryCard` | 충족/미충족/확인 필요/해당 없음, 보완 위치 |
| `DocumentPanel / DocumentCard` | 종류·버전·누락·상태·생성·저장·열기·완료 |
| `ChecklistPanel` | 사건의 작성·진행 조건, 누락 항목 바로 입력 |
| `SourcePanel / CitationDrawer` | 조문 원문, 시행일·적용 기준·패키지 버전 |
| `TransitionFooter / ExceptionDialog` | 진행 가능 상태, 제한 사유, 예외 입력 |
| `JobStatus / ErrorBanner` | AI·문서·백업 작업 진행, 재시도·취소·수동 전환 |

서버 상태는 TanStack Query, 순수 UI 상태는 Zustand, 폼은 React Hook Form+Zod를 구현 기본값으로 한다. TypeScript DTO는 OpenAPI에서 생성한다. 사건 확정 상태·규칙 결과를 프론트에서 별도로 계산하지 않는다. 대화 내용을 재해석해 사건을 복원하지 않는다.

### 3.4 챗봇 메시지 타입

`intro`, `question`, `user_text`, `inline_form`, `candidate_review`, `rule_summary`, `answer`, `document_notice`, `transition_notice`, `system_notice`를 허용한다. 메시지는 `id, case_id, step, type, role, payload, created_at, request_id`를 가진다. HTML 실행, 모델이 제공한 임의 React 구성요소, 임의 버튼 명령을 허용하지 않는다.

- 입력 도구: 날짜 입력, 사실 정정, 위원 명단, 자료 목록, 현재 단계 필수항목. 단계에 맞는 도구만 노출.
- Enter 전송, Shift+Enter 줄바꿈. 한국어 IME 조합 중 Enter는 전송하지 않음.
- 1회 자유 입력 상한 8,000자(제품 기본값). 초과 시 나누어 입력하도록 안내하고 입력을 잃지 않는다.
- 입력 중 800ms 디바운스로 암호화된 앱 저장소에 임시 저장. 저장 성공/실패를 표시하고 미저장 상태에서 화면 전환 시 안내한다. localStorage/IndexedDB에 사건 본문을 평문 보관하지 않는다.
- 자유 질문은 현재 업무 대화에 섞어 입력 가능. `질문하기/사건정보 입력` 보조 선택을 제공하되 강요하지 않는다.
- AI 처리 중에도 다른 폼 입력과 저장 가능. 사건당 AI 작업은 1개 실행, 새 요청은 대기·기존 취소 중 선택한다.
- 스크롤을 올려 읽는 동안 새 답변으로 강제 하단 이동하지 않는다. `새 메시지` 버튼 제공.

### 3.5 확인 카드 및 정정 UX

예: `행위일은 10일이 아니라 12일이고, 시효는 어떻게 되나요?`

1. 기존 날짜와 대화 맥락으로 연·월이 명확한 경우에만 12일을 후보로 제시한다. 불명확하면 연·월을 질문한다.
2. 카드에 `행위일: 기존 값 → 변경 후보`, 사용자의 원문을 표시한다.
3. `선택한 값 반영`, `수정 후 반영`, `반영하지 않기`를 제공한다.
4. 질문 답변은 현재 확정값 기준임을 표시하고, 후보 적용 후 재계산할 수 있게 한다. 확인하지 않은 날짜로 확정 기한을 표시하지 않는다.
5. 반영 성공 후 사건 revision 증가, 관련 규칙 재평가, 문서 재검토 표시. 다른 카드가 오래되면 새 확인을 요청한다.

폼에 사용자가 직접 입력한 값은 `저장` 버튼을 눌러 명시적으로 확정한다. 저장 전 입력은 임시 상태다. AI 정리 문구 역시 사용자가 `초안 문구로 사용`을 선택해야 문서에 들어간다. 앱은 사실 필드·초안 제안 확인만 제공하며 문서 전체 문장 편집은 한글에서 한다.

### 3.6 문서 패널

카드에는 문서명, 문서 버전, `초안/작성 완료`, `필수 누락 N/재검토 필요`, `공식 서식/업무 보조 양식/검토 대기`를 표시한다.

- 생성 전: `초안 만들기`.
- 생성 후: `내용 확인`, `HWPX 저장`, `한글로 열기`, `새 버전 만들기`, `작성 완료`.
- 내용 확인은 구조화된 항목·문단·누락 목록의 읽기 전용 미리보기다. 한글의 페이지 배치 미리보기라고 표시하지 않는다.
- `작성 완료`는 선택한 버전의 필수값 충족·최신성·사용자 확인을 서버에서 검사한다. 미검토 공식 서식은 완료 불가이며 업무 보조 초안으로만 저장 가능.
- 완료 버튼 옆에 `앱 초안의 작성 상태이며 결재·교부 완료를 뜻하지 않습니다.`를 제공한다.
- 한글로 열기는 외부 저장본을 연다. 외부에서 편집·저장했는지는 추적하지 않는다. 다음번 앱 초안 재생성은 새 파일이다.
- 전체 필수정보가 없더라도 누락 표시가 있는 초안 저장은 가능하다. 관련 초안 생성과 투표용지 출력 자체를 절차 미충족만으로 금지하지 않는다.

### 3.7 체크리스트·근거·진행

체크리스트는 `문서에 필요한 정보`와 `다음 단계 확인사항`으로 나눈다. 완료율 점수·담당자 이름·업무 평가 그래프는 없다. 피해자 고지처럼 공식 서식에 포함된 안내를 중복 체크 항목으로 만들지 않는다. 항목 클릭 시 해당 폼을 열고 포커스한다.

진행 버튼을 누르면 서버의 최신 전이 평가를 받는다. 차단 시 설명 패널을 열어 이유·근거·보완 버튼·예외 진행 버튼을 보여준다. 단순 비활성 버튼만 두어 사용자가 이유를 찾지 못하게 하지 않는다.

예외 대화상자는 모든 현재 차단 항목, 사유 입력, `요건이 충족된 것으로 바뀌지는 않습니다` 안내, `사유를 저장하고 다음 단계`를 제공한다. 공백만 있는 사유는 거절한다. 최소 글자 수로 형식적 긴 글을 강요하지 않는다(최대 2,000자). 묶음 사유를 쓰더라도 대상 결과 ID 전체를 명시한다.

근거 탭은 제목·조문·원문 발췌·발행기관·시행일·적용 기준일·검토 상태·버전을 표시한다. 출처가 없으면 녹색 체크 대신 `근거 확인 필요`로 표시한다.

### 3.8 기타 화면과 오류

- 사건 목록: 이름/내부번호/공식번호 검색, 최근 수정순 기본, 상태·단계 필터. 동일 이름은 중복 가능 안내만 하며 자동 병합하지 않는다.
- 기한 안내: 계산 근거가 검토된 기한만 날짜·D-day 표시. 3일 이내 강조는 UI 설정이며 법정 기한 규칙과 다르다. 근거 부족은 날짜 대신 확인 필요.
- 삭제: 종결은 보관한다. 별도 사건 삭제 기능은 §12.6의 확인 절차와 백업 범위 안내를 적용한다. 시험 데이터 초기화는 별도 개발 프로필에서만 제공한다.
- 실패: AI 시간 초과는 `직접 입력으로 계속`, HWPX 열기 실패는 `저장 위치 보기`, 저장 실패는 재시도·입력 유지, 디스크 부족은 필요 공간 안내.
- 로딩·빈 목록·모델 없음·자료 미확보·잠금·백엔드 재시작 화면을 각각 구현한다. 무한 스피너로 방치하지 않는다.
- 접근성: 탭 이동·포커스 복원, 아이콘의 접근성 이름, 색상 외 문구, 스트리밍 알림 과다 방지, WCAG AA 수준 대비를 목표로 검증한다.

## 4. 10단계 업무 상세설계 — 추가 의견 반영본

### 4.1 적용 원칙

공통 흐름은 `설명 → 질문·입력 → 사용자 확인 → 필요한 서류·처리 방법 안내 → 초안 생성 → 다음 단계`다. 절차를 수행했다는 확인서를 다시 업로드하거나 조사결과를 비교·판정하기 위한 추가 입력을 요구하지 않는다.

**1차 버전에서 제외:** 진술·증거 대조, 사실별 인정 판단, 불일치 기록, 조사결과 분석, 신청별 접수·허용 관리, 집행정지·연기·감면 워크플로, 실제 입소일·종료·집행결과 추적, 법무검토 완료 체크 강요, 적법성심사 요청서 생성. 단, 사용자가 조사 내용을 바탕으로 혐의사실·문서값을 직접 정정하는 것은 지원한다.

필수 입력은 해당 초안 작성에 필요한 범위로 제한한다. 의견서의 법령 설명·서식 번호·부대 사례는 검토 입력이며 확정 법률 데이터가 아니다. 1~10은 업무 단계, 1차·2차·3차는 제품 출시 범위이므로 구분한다.

### 4.2 S01 사건 등록·기초검토

- 질문: `대상자의 성명·계급·소속을 알려주세요.` → `징계혐의사실을 행위별로 입력해 주세요.` → `현재 확인된 수사·감사 관련 통보가 있나요?`
- 대상자 폼: 성명 / 계급·소속을 같은 행에 배치. 군·신분은 육군/병 고정.
- 행위 폼: `acts[]`에 안정된 ID, 행위명, 징계 건명 후보, 내용, 장소, 일자 모드, 단일일/시작일·종료일/자유서술 날짜를 저장. `행위 추가`로 여러 행을 만든다.
- 날짜 모드: exact/range/free_text/unknown. 자유서술도 원문을 보존하고 계산할 수 없는 경우 시효 확인 필요. 모든 행위를 하나의 일자·시효로 묶지 않는다.
- 공식 징계번호·부여기관은 선택 입력이며 **번호가 없어도 단계 진행 가능**. 문서별 필수 여부는 별도 검토. 번호 받은 날은 수집하지 않는다.
- 번호기관 안내는 부대 매핑에서 가져온다. 의견서의 보병 여단/포병 대대 예시는 검토 대기 자료이며 군 전체에 고정 적용하지 않는다.
- 규칙 영역: 행위별 시효·관할·이송·수사 통보 관련 안내. 미확인 법적 기준은 확인 필요.
- 문서: D01 사건 등록 정리표, D02 기초 사실 정리. D03 번호 관련 통보·D04 이송 초안은 실제 필요와 샘플이 확인된 경우만 활성화하는 보조 항목.
- 지원 범위 밖 신분은 안내 후 확정 금지. 앱 내부 관리번호는 자동 생성하지만 공식 번호 부여라고 표시하지 않는다.

### 4.3 S02 조사할 사실 정리

- 질문: `각 행위에 관해 확인하려는 내용과 사건과 관련된 사람을 알려주세요.` → **`당시 현장에 있었던 사람 또는 목격자가 있었나요?`**
- 필드: `acts[].narrative, issue_notes`; `related_parties[].relation, alias, linked_act_ids, known_context`.
- 관계 선택: **혐의자·피해자·목격자·기타**. 신고자 분류를 제공하지 않는다. 혐의자 신상은 S01에서만 관리한다.
- 피해자는 `피해자 A`와 같은 비식별 표기로 관리한다. 피해자 이름·연락처 전용 입력 필드와 문서 자동 삽입 기능을 만들지 않는다. 일반 자유 입력에도 식별정보를 넣지 않도록 안내하며 자동 탐지로 완전 차단된다고 주장하지 않는다.
- 프로그램은 이미 입력된 관련자와 행위의 연결을 바탕으로 S03에 조사할 사람·질문 후보를 추천한다. 없던 인물·연락처를 생성하지 않는다.
- 문서: D05 혐의사실 정리 초안. D06 부가금 검토 보조표는 적용 근거 확인 시 선택 제공.
- 과거 처분과 같은 확인 사항은 필요할 때 안내하되 앱이 과거 사건을 조회·판정하거나 증거 분석을 하지 않는다.

### 4.4 S03 조사와 자료 수집

- 화면 영역: `조사가 필요한 내용` / `관련자별 질문 추천` / `진술서 양식` / `상벌유무 확인` / `마지막 확인사항`.
- 질문: `앞에서 입력한 관련자별로 확인해 볼 내용을 정리했습니다. 필요한 질문을 선택해 사용하세요.`
- 추천은 역할별 정형 질문을 기본으로 하고, 선택적으로 Kanana가 입력된 사건 맥락에 맞게 표현만 정리한다. 채택·수정·제외 가능하며 조사 미실시를 위반으로 표시하지 않는다.
- 피해자 질문 예: 피해로 설명한 내용·발생 경위·당시 상황. 목격자 질문 예: 직접 본 행동·들은 발언·시간과 장소. 유도 질문·진술 강요 표현을 피한다. 답변 기록·상호 대조는 요구하지 않는다.
- **D30 관련자 진술서:** 의견서상 육군 규정 별지 제3호 후보. 대상자가 직접 작성하는 빈 공식 서식을 원형대로 제공. 별지 제2호 진술조서와 혼동하지 않는다. 조사 답변을 프로그램에 재입력하지 않는다.
- 자료 목록은 사용자가 원할 때 명칭·종류·간단한 설명만 입력(D07). 파일·경로·진술 비교·신빙성·사실별 확인·불일치 결과 입력 UI 없음. D08 비교표는 v1 제외.
- **상벌유무 확인:** `미확인/없음/있음`과 확인한 상·벌의 종류·일자·내용 등 해당 공식 서식 필드. 완료를 담당자 점검 점수로 만들지 않는다. D31 상벌발췌확인서 초안 제공. 서식 번호는 원문 확인 대기.
- **피해자 의사:** 피해자별 비식별 ID에 `피해사실 진술 의사`, `위원회 일정 안내 희망`, `결과 통보 요청`을 yes/no/unknown으로 저장. 실제로 확인한 의사만 사용자 저장. 이후 단계에서 재사용·수정 가능.
- 마지막 확인사항은 미확인·추가 확인할 내용을 사용자가 메모하는 선택 입력. 조사결과 판정 기능이 아니다.
- 진술서 작성·처리 방법과 상벌 확인 방법을 안내한다. 조사 여부 증명서 제출이나 관련자별 조사 완료 체크를 강요하지 않는다.

### 4.5 S04 조사결과보고·징계의결요구 검토

- 첫 질문: **`조사 후 처음 입력한 징계혐의사실에 추가·제외·건명 또는 내용 변경이 있나요?`**
- 선택: 변경 없음 / 행위 추가 / 행위 제외 / 건명·내용 수정. 사용자가 변경한 사항만 반영하고 AI가 사실을 인정·배척하지 않는다.
- 제외한 행위는 현재 문서 대상에서 제외하되 수정 이력은 정책상 보관한다. 버전별 혐의사실 스냅샷을 생성해 문서 간 일관되게 재사용한다.
- D09 조사결과보고: 의견서상 별지 제6호 후보. 원본 서식의 필드·배치 그대로 생성. 사용자가 확인한 사실·조사 의견을 입력하고 파일 편집은 한글에서 한다. 확정본 업로드 없음.
- 일정·휴가 현황은 **선택 정보**, 입력하지 않아도 진행 가능. D10 집행 여건 정리표는 선택 보조 초안이며 양정 근거로 자동 사용하지 않는다.
- 하단 CTA 명칭: **`징계의결요구 검토`**. 선택지는 `의결요구 절차로 진행` / **`징계의결 불필요 검토`**.
- 불필요 검토: 사용자가 의결불요구 사유를 입력한다(예시는 판단 참고일 뿐 법적 허용 사유 확정 아님). 검토된 규칙으로 특별한 사유 없이 의결요구해야 하는 사건인지 안내한다.
- D32 징계의결불요구 사유서(의견서상 제6호의2), D33 서면경고장(제8호 후보, 해당 시)을 생성한다. 병 사건에서의 적용 가능성은 검토 후 활성화한다. 간부 사건 지원을 확대하지 않는다.
- 불요구 결정 시 5~10단계를 거치지 않고 즉시 종결 절차로 진입 가능. 종결 시 보관하고 삭제는 별도 기능으로 분리한다(§12.6). 문서 저장 기회를 제공한다.
- 법무검토·보완조사 완료 체크 없음. 필요하면 S03으로 돌아가 입력된 관련자·질문을 수정한다.

### 4.6 S05 의결요구·통지

- 필드: 요구일, 개최 예정 일시, 개최 장소·찾아오는 방법, 문서별 교부 상태와 **실제 받은 일시**, 통지 관련 특별한 사정.
- D11 의결요구서, **D12 징계의결요구 고지서(제10호 후보)**, **D13 출석통지서(제11호 후보)**, **D14 징계의결요구고지서·출석통지서 수령 확인서(업무 보조 양식)**, D15 피해자 안내문.
- D12의 부가금 관련 부분은 공식 서식과 적용 요건에 따라 선택. 미확인 내용을 자동 기재하지 않는다.
- D14에는 `받은 날` 대신 `받은 일시`. 공식 규정 별지인 것처럼 표기하지 않는다.
- D15는 심의대상자를 명시하고 장소 안내를 충분히 입력 가능하게 한다(부대·회의실·방문 경로 안내). 피해자 이름·연락처는 넣지 않는다. 외부 지도 API를 쓰지 않는다.
- S03의 피해자 의사를 재사용하여 해당 문서의 생성 필요를 제안한다. 사용자가 확인한 데이터가 바뀌지 않았다면 동일 질문을 반복하지 않는다.
- 통지 기간에 문제가 있는 날짜도 선택할 수 있다. 빨간 경고·검토된 근거를 표시하고 `특별한 사정`을 입력받는다. 예외 기록 후 진행 가능하나 동의·전역 임박만으로 법적 적정성을 자동 확정하지 않는다.
- 완료 관련 확인은 교부 대상 문서별 실제 교부·도달 입력에 집중한다. 증빙 업로드 없음. 신청별 접수·허용 관리(대리인·열람·복사·의견서·증거제출 등)는 v1 제외하고 필요한 일반 처리 방법만 근거와 함께 안내한다.
- **D16 투표용지 준비를 이 단계에서 제공**, S06에서도 재생성 가능. 병 신분 고정, 위원 수·여분 수를 입력받아 A4 한 장에 여러 장 배치. 제공될 실제 샘플의 칸 수·크기대로 페이지 분할. 서식 미확보 상태는 샘플 테스트로 명시한다.

### 4.7 S06 위원회 심의

- 위원 표는 추가·제외·출석/불참 선택 지원. 불참 사유 입력은 필수가 아니며 v1 별도 관리하지 않는다.
- 필드: 역할(위원장/위원), 신분·계급·선임 여부, 필요한 범위의 성별, 출석, 제척·기피·회피 관련 선택. 구성 기준과 제척 설명은 검토된 원문으로 제공한다.
- `제척·기피·회피` 도움말은 의견서가 언급한 친족·피해자·직접 조사 등 항목을 원 규정과 대조해 제공한다. 일부 인용 목록을 완전한 법적 목록으로 표시하지 않는다.
- 의결서 필드 순서: **당사자 및 본인 참여여부(정확한 서식 용어 검토), 심의대상사실 인정여부, 주요 문답, 최후 진술, 위원회 논의 및 투표 결과**. 이는 사용자가 입력한 위원회 기록이며 프로그램이 증거로부터 도출하지 않는다.
- **징계심의대상사실**은 채택된 고지서 사실 스냅샷을 그대로 사용. 임의 재요약 금지. 증거 연결·증거판단 입력·대조 기능 제외.
- 표결 입력은 처분 종류·기간·표 수. 검토된 경중·기간 비교 규칙으로 가장 무거운 의견부터 합산해 과반 도달 지점의 결과를 계산한다. 기권·무효표·동률·정족수 기준은 법무 검토 전 자동 판정 보류.
- 계산 결과와 근거·집계표를 보여주고 사용자가 **`이 결과를 의결서 초안에 반영`**해야 저장한다. 자동 계산은 위원회 자체의 의결행위를 대신하지 않는다.
- D17 의결서 생성. 서명본 업로드 없음. 개최일 변경 시 S05 통지 관련 입력과 문서를 재검토로 표시하고 특별한 사정 입력 경로를 유지한다.

### 4.8 S07 징계권자 조치

- 적법성심사 적용 시 **군인권지키미에서 요청하도록 안내**하고 요청 완료 여부·일자 및 사용자 입력 회신 내용만 받는다. 외부 시스템 접속·자동 전송·로그인·요청서 생성(D18)은 v1 제외.
- 의견 수령 후 가능한 다음 절차를 검토된 규칙으로 안내한다. 용어는 **심사청구**를 사용하며 재심사를 별도 자동 워크플로로 만들지 않는다. 적법 의견 자체가 심사청구를 불가능하게 한다고 표시하지 않는다.
- 감경은 사용자 사유 텍스트 입력. 예시 문구는 검토된 정상참작 규정에서 가져오고 자동으로 사용자 사유를 채우지 않는다. 사유 증빙 파일 업로드 없음.
- 강등 등 승인 필요 시 D19 승인 건의 공문. 수신처는 검증된 부대 매핑에서 제안하고 사용자 확인.
- 승인 문서 안내 하단에 송부할 기록 사본·원본과 회신 방식 등 확인된 업무 안내를 제공. 원본 스캔·등록은 요구하지 않는다. 승인권자 조치란은 사용자 입력 회신을 반영하거나 공란 유지.
- 사용자가 입력한 징계권자 최종 조치로 처분 스냅샷을 만든다. 기본 제한·예외 진행 정책은 유지하되 승인을 받았다는 허위 상태를 생성하지 않는다.

### 4.9 S08 처분서 교부

- D21 처분서: **제21호 후보 서식**, D22 수령증: **제22호 후보**, D23 피해자 결과 통보: **제22호의3 후보**. 원본 확보 후 확정한다.
- 처분 단계 용어는 **징계대상사실**. 조사 단계는 징계혐의사실, 요구·심의 단계는 징계심의대상사실. 동일한 채택 사실 스냅샷에 단계별 표제만 매핑한다.
- 처분서는 공식 고정 본문 **1페이지 + 징계대상사실 별지**를 목표로 템플릿 구현. 긴 사실을 본문에 넣어 늘리지 않는다. 정확한 고정 문구는 실제 육군 병 서식 원문에서 가져온다.
- 외부 의결서·처분서를 읽어 비교하는 기능 없음. 내부 문서의 공통 사실 스냅샷 재사용과 변경 영향 안내만 제공.
- 교부 완료 여부·일시/불능 사유를 입력. 실제 도달 미확인 시 다음 집행 안내에서 확인 필요를 표시한다. 예외 진행해도 실제 도달이 기록된 것으로 간주하지 않는다.
- S03에서 확인한 피해자 요청을 재사용하고 필요 시 수정. 피해자 식별정보·연락처 필드 없음. 개인정보 취급 유의 문구는 시작 화면과 관련 카드에 제공한다.
- 비공개 의무 안내가 확인된 공식 서식에 포함되면 그대로 출력하며 **별도 고지 여부 체크박스는 만들지 않는다**.

### 4.10 S09 집행 관련 문서·처리 안내

- 목적: 처분에 맞는 인사명령·입소 의뢰 등 서류와 발송·처리 방법을 안내하고 필요한 초안을 생성.
- D24 인사명령 요청 자료, D27 군기교육 입소 의뢰 공문. D26은 시스템에 이행 결과를 입력시키는 체크리스트가 아닌 읽기 전용 처리 안내로 제공.
- 부대·대상자 소속·처분별 수신처를 매핑에서 제안하고 문서에 반영하기 전 사용자 확인.
- 공문에 필요한 예정 일정은 선택/서식별 필수 필드로 받을 수 있다. 이것은 **실제 입소일 등록·종료 확인·집행결과 기록과 다르다**.
- 실제 입소·종료·연기·중지·집행결과 추적은 v1 제외. 관련 문의가 오면 근거 안내만 제공하고 데이터 입력 워크플로를 만들지 않는다.

### 4.11 S10 결과 정리

- D28 결과보고는 **별지 제36호 후보**에 맞춘다. D29 기록 정리 목록은 선택 보조 양식.
- 사용자에게 보고서에 포함되는 값·필요 서류·수신처·처리 방법을 안내한다. 온나라 상신을 직접 실행하거나 보고 등록·편철 완료를 의무 입력시키지 않는다.
- 보고서에는 검토된 허용 필드만 사용하고 피해자 연락처·위원별 표결 등 불필요한 데이터를 기본 포함하지 않는다. 외부 첨부 자동 검사라고 표현하지 않는다.
- `필요 문서 저장 → 결과 정리 완료/사건 종결`을 제공. 프로그램이 실제 집행·불복 절차가 끝났다고 보증하지 않는다.
- 종결은 자료를 보관하고 삭제는 별도 기능으로 분리한다(§12.6).

### 4.12 부대별 수신처·접수처 안내

부대 이름에서 계층이나 인사권을 AI가 추론하지 않는다. 검토된 디렉터리와 사용자 확인 설정을 사용한다.

- 단위: `source_unit_id`, `document_purpose`, `subject_scope`, `disposition_condition`, `destination_unit_id`, `destination_department`, `submission_guidance`, `effective_from/to`, `source_reference`, `verification_state`.
- 목적 코드: 징계번호 부여, 승인 건의, 심사청구, 항고 접수, 인사명령 통보, 입소 의뢰, 결과보고.
- 우선순위: 사건별 사용자 확정값 > 유효한 세부 매핑 > 확인된 상위 기본값. 미등록·중복·기간 불일치이면 `수신처 확인 필요`, 임의 부대명 자동 완성 금지.
- 화면: 수신처 후보·매핑 기준·확인 상태 → 사용자 수정/확인 → 사건 recipient snapshot 저장 → 문서 반영.
- 디렉터리 업데이트는 기존 초안·사건 수신처를 바꾸지 않는다. 달라진 항목만 재확인 안내.
- 의견서의 1사단·20기갑여단·3군단 사례는 **검증 대기 참고 사례**로만 기록하며 운영 패키지에 현행 확정 매핑으로 넣지 않는다.

## 5. 기술 아키텍처와 실행 구조

### 5.1 구현 기본값

| 계층 | 선택 | 이유·검증 항목 |
|---|---|---|
| 데스크톱 | Electron + electron-builder, Windows x64 설치본 | 브라우저 런타임 포함으로 오프라인 설치 단순화. 메모리·실행 정책 검증 |
| 프론트 | React + TypeScript + Vite + Tailwind | 챗봇·입력 카드·로컬 화면, 모든 정적 자원 번들 |
| 백엔드 | Python 3.11 계열 + FastAPI + Pydantic 2 | 입력 스키마·업무 서비스·OpenAPI 계약 |
| 패키징 | PyInstaller onedir | 실행 시 압축 해제 비용 감소, Python 설치 불필요 |
| DB | SQLCipher 4 기반 SQLite, SQLAlchemy 2 + Alembic | 암호화 사건 DB. Windows 드라이버 빌드·배포를 초기 검증 |
| 파일 보호 | Python cryptography의 AES-256-GCM, Argon2id 키 유도 | 자체 암호 알고리즘 구현 금지 |
| AI | 별도 Python 작업 프로세스 + llama-cpp-python CPU 빌드 | 모델 오류·메모리 문제와 업무 API 분리 |
| 문서 | HWPX ZIP/XML 템플릿, 안전한 XML 파서 | 공식 서식 치환·반복행, 한글 COM 자동화 기본 의존 없음 |
| 검색 | 로컬 조문 카탈로그 + FTS5 trigram/동의어 | 첫 배포 기본. 의미 검색은 검증된 선택 확장 |
| 시험 | pytest, Vitest, Playwright + 실제 Windows/Hancom 수동 시험 | 도메인·UI·오프라인·파일 호환성 구분 |

정확한 패치 버전은 A 단계에서 호환성을 확인하여 `package-lock.json`, Python 해시 잠금 파일, `release-manifest.json`에 고정한다. `latest`, 실행 시 pip/npm 다운로드, 처음 실행할 때 모델 다운로드를 금지한다. SQLCipher의 사용권·배포 구성과 Windows 패키징이 실패하면 평문 SQLite로 몰래 대체하지 않고 해당 기술 과제를 미완료로 남긴다.

기존 PRD의 Tauri/Ollama/LangChain/LlamaIndex/벡터 DB 선택지는 동시 도입하지 않는다. 본 설계는 Electron·직접 서비스 계층·단일 추론 엔진으로 좁힌다. 검색은 정확한 조문·동의어 검색부터 완성하고 의미 검색 품질이 필요한 경우 별도 ADR로 검증해 확장한다. 존재하지 않는 `bge-m3 경량판` 같은 불명확한 모델명을 사용하지 않는다.

### 5.2 프로세스 경계

```mermaid
flowchart LR
    U[React 챗봇 화면] --> P[제한된 preload IPC]
    P --> E[Electron main]
    E --> B[FastAPI loopback]
    B --> C[사건·단계·규칙 서비스]
    C --> DB[(암호화 사건 DB)]
    B --> H[HWPX 생성 작업]
    B --> K[로컬 근거 검색]
    B --> W[별도 Kanana 작업 프로세스]
    H --> V[암호화 생성본 저장소]
    E --> X[사용자가 저장한 HWPX / 한컴 한글]
```

1. Electron 단일 인스턴스 락 획득. 앱 소유 데이터 디렉터리와 업데이트 복구 상태 확인.
2. Python 프로세스를 자식으로 실행. `127.0.0.1`의 OS 할당 포트에만 바인딩한다. `0.0.0.0` 금지.
3. 부모가 생성한 실행별 256비트 서비스 토큰을 상속 파이프로 전달한다. 명령줄·로그·renderer에 노출하지 않는다. 포트는 준비 완료 메시지로 부모에게만 알린다.
4. renderer는 허용된 IPC만 호출한다. main이 토큰을 붙여 로컬 API에 전달한다. CORS 허용 없음, Host loopback 검증. 프로세스 토큰과 사용자 로그인 세션은 구분한다.
5. 로그인으로 DB·파일 키 잠금 해제. UI 준비 후 필요 시 AI 작업 프로세스 로딩.
6. 종료 시 입력 저장·작업 취소·DB close·키 해제. 자식 프로세스 잔존 여부 확인.

`contextIsolation=true`, `nodeIntegration=false`, renderer sandbox와 CSP 사용. 외부 탐색·새 창·임의 URL·임의 shell 명령을 차단한다. `app://` 번들 화면만 로드하고 외부 웹뷰를 넣지 않는다. preload는 `invoke(operation, typedPayload)`와 작업 이벤트 구독만 제공하며 허용된 operation과 payload를 검증한다.

### 5.3 디렉터리와 파일 수명

```text
설치 디렉터리(읽기 전용 취급)/
  app/ frontend/ backend/ model/ content/ licenses/ manifest.json
%LOCALAPPDATA%/DisciplineAssistant/
  vault-header.json                 # 솔트·키 봉투·포맷 버전, 평문 사건정보 없음
  vault/cases.db                    # SQLCipher, journal/WAL도 보호 확인
  vault/blobs/<uuid>.enc            # 앱 관리 HWPX·비공개 자료 패키지
  vault/drafts/                     # 필요 시 암호화 임시 입력
  backups/                         # 암호화 자동 백업
  staging/                         # 암호화 설치·복원 준비 영역
  logs/                            # 사건 내용 없는 운영 로그
```

외부 편집본은 사용자가 선택한 저장 위치에 별도로 생성한다. 최초 `한글로 열기` 때 저장 위치를 선택하게 하며 plaintext 내부 원본을 몰래 남기지 않는다. 외부 편집용 파일은 앱 암호화·자동 백업 범위 밖임을 저장 화면에서 짧게 설명한다.

### 5.4 서비스 경계

- `AuthService`: 잠금·복구·키 봉투. 개인 식별 없음.
- `CaseService`: 확정 필드, revision, 설정 스냅샷.
- `ConversationService`: 대화·질문 시퀀스·후보·임시 입력.
- `RuleService`: 검토 상태·적용 버전·결정론적 평가.
- `WorkflowService`: 전이 평가·예외·대기·종결·정정 영향.
- `DocumentService`: 필수값 평가·스냅샷·생성·완료·내보내기.
- `KnowledgeService`: 원문·검색·출처 검증.
- `RecipientService`: 검증된 부대별 수신처 매칭·사용자 확인 스냅샷.
- `InvestigationGuideService`: 입력된 관련자별 질문 추천, 조사결과 수집·판정 없음.
- `VoteCalculationService`: 검토된 순서·정족수 기준 계산과 사용자의 결과 채택.
- `RetentionService`: 종결 보관·별도 삭제·백업 범위 안내.
- `InferenceService`: 큐·추출·요약·검색 답변, 사건 DB 직접 쓰기 금지.
- `BackupService / UpdateService`: 스냅샷·암호화·검증·원자적 교체·복구.

외부 프로세스인 AI에는 필요한 필드만 전달한다. DB 접속키·비밀번호·전체 사건 목록을 프롬프트로 보내지 않는다.

## 6. 데이터 모델 상세

### 6.1 공통 규약

ID는 UUID, 시간은 UTC ISO 8601, 업무 날짜는 별도 DATE, 금액·일수는 단위를 가진 정수/Decimal 문자열로 저장한다. SQLite의 JSON은 Pydantic으로 검증 후 저장한다. SQL 문자열 직접 조합 금지. FK 활성화, 적절한 UNIQUE·CHECK·인덱스를 적용한다.

변경 가능한 사건은 `revision INTEGER NOT NULL`을 가진다. 사건 데이터·이벤트·후보 반영·예외 전이는 트랜잭션으로 저장한다. 로그인 시 모든 사용자에게 같은 사건이 보이며 `assignee`, `performance_score`, 개인별 작업 통계 필드는 만들지 않는다.

### 6.2 테이블 명세

| 테이블 | 주요 필드 | 제약·용도 |
|---|---|---|
| `cases` | id, internal_number, title, subject_json, official_number, numbering_authority, current_step, lifecycle, revision, unit_snapshot_json, created_at, updated_at | current_step 1~10, internal_number UNIQUE, subject 범위 army/enlisted |
| `case_facts` | id, case_id, scope, entity_id, field_key, value_json, knowledge_state, source_message_id, confirmed_at, revision | `(case_id,scope,entity_id,field_key)` UNIQUE, 확인 사실의 단일 원본 |
| `case_entities` | id, case_id, kind, position, archived_at | act/material/related_party/victim_preference/award/notice/member/vote/review/recipient의 반복 객체 ID·순서 |
| `case_step_states` | case_id, step, state, acknowledged_at, advanced_at, needs_review, last_evaluation_id | `(case_id,step)` PK. 과거 진행 사실과 재검토 플래그 분리 |
| `case_events` | id, case_id, type, occurred_on, payload_json, recorded_at, supersedes_id | 도달·회신·조사 관련 절차 중지 등 사용자 입력 사실. 집행 중지·집행결과 이벤트는 v1 미지원. 정정은 이전 이벤트 참조 |
| `chat_messages` | id, case_id, step, role, type, payload_json, request_id, created_at | `(case_id,created_at,id)` 인덱스 |
| `draft_inputs` | case_id, step, widget_id, content_json, saved_at | 암호화 DB 내부 임시 입력, 확정 facts와 분리 |
| `candidate_sets` | id, case_id, message_id, base_revision, status, model_build_id, created_at | pending/accepted/rejected/stale |
| `candidate_fields` | id, candidate_set_id, field_path, old_value_json, proposed_value_json, source_span_json, disposition | source span 검증. 거절 필드는 확정하지 않음 |
| `rule_evaluations` | id, case_id, case_revision, purpose, ruleset_version, evaluated_at | 문서 평가/전이 평가/일반 점검 구분 |
| `rule_results` | id, evaluation_id, rule_id, rule_version, status, severity, input_fingerprint, source_ids_json, message, remediation_json | status와 차단 강도를 분리 |
| `exception_records` | id, case_id, step, evaluation_id, result_ids_json, reason, input_fingerprint, created_at | 해당 평가·해당 전이에만 유효 |
| `workflow_transitions` | id, case_id, from_step, to_step, evaluation_id, exception_id, revision, created_at | 경로·정정 영향 설명용. 개인 추적 없음 |
| `documents` | id, case_id, step, type_id, latest_version_id | 사건·문서 종류의 논리 객체 |
| `document_versions` | id, document_id, version_no, case_revision, snapshot_json, template_id, template_version, ruleset_version, status, missing_json, review_required, blob_id, digest, created_at | `(document_id,version_no)` UNIQUE. 생성 당시 데이터 불변 |
| `document_exports` | id, version_id, export_capability_id, exported_at | 허용된 로컬 저장 위치 연결, 외부 내용 읽기 없음 |
| `managed_blobs` | id, relative_path, encrypted_size, digest, media_type, key_version | 상대 경로만, 파일명에 성명 없음 |
| `content_packages` | id, version, digest, issuer, installed_at, review_state, effective_metadata_json | 원문·서식·규칙 패키지, 이전 참조 버전 보존 |
| `source_articles` | id, package_id, document_name, article_locator, text, effective_from, effective_to, source_origin, review_state | 확인된 원문. 버전 불변 |
| `unit_directory` | id, name, parent_id, unit_type, source_reference, verification_state | 부대 계층은 확인된 자료만 |
| `recipient_routes` | id, source_unit_id, purpose, conditions_json, destination_json, effective_from/to, verification_state | 부대별 수신·접수처 후보 |
| `allegation_snapshots` | id, case_id, version, act_ids_json, content_json, confirmed_at | 고지·의결·처분 문서에서 같은 채택 사실 재사용 |
| `template_catalog` | id, version, title, stage, category, required_schema_json, mapping_json, source_ids_json, review_state | official/assistant 양식 구분 |
| `rules_catalog` | id, version, evaluator_key, parameters_json, applicability_json, source_ids_json, review_state, dependencies_json | 외부 임의 코드 저장 금지 |
| `settings` | key, value_json | 부대·문서별 수신처·AI·기한 UI·백업 설정 |
| `jobs` | id, type, case_id, base_revision, state, progress_json, result_ref, error_code, created_at | 재시작 후 running은 interrupted로 전환 |
| `idempotency_keys` | key, operation, payload_hash, response_json, created_at | 중복 변경 방지. 동일 키 다른 본문 거절 |
| `backup_history` | id, created_at, kind, format_version, app_version, schema_version, digest, verified_state | 평문 개인 정보 없이 목록 구성 |

논리 필드 주소는 `/subject/name`, `/acts/{uuid}/occurred`, `/committee/members/{uuid}/attendance`처럼 안정된 ID를 사용한다. 배열 인덱스를 장기 참조로 쓰지 않는다. 관계형 메타데이터와 case_facts에 같은 확정값을 중복 저장하지 않는다. 예를 들어 members의 속성은 case_facts, 구성원 ID·순서는 case_entities에 둔다. 표 화면 DTO는 서비스가 조립한다.

### 6.3 지식 상태

`knowledge_state = known | explicitly_none | not_applicable | unknown`으로 구분하며 미입력은 레코드 없음이다. `known`은 타입에 맞는 값 필요, 나머지 상태의 값은 null과 사유·사용자 설명으로 관리한다. `not_applicable` 선택만으로 검토된 법적 적용 조건을 덮어쓰지 못한다. 조건이 충돌하면 확인 필요로 표시한다.

문서 필수 여부에는 값뿐 아니라 지식 상태를 적용한다. 필수 날짜가 unknown이면 완료 제한이다. 사용자 확인이 필요한 법적 분류와 실제 사실은 서로 다른 필드로 둔다.

### 6.4 상태 모델

- `case.lifecycle`: `active`, `waiting`, `suspended`, `transferred`, `closed`, `archived`.
- `step.state`: `not_started`, `active`, `advanced`, `advanced_with_exception`, `not_applicable`. `needs_review` 별도.
- `document.status`: `draft`, `completed`. `review_required` 및 `missing_fields` 별도. 외부 교부 상태는 documents에 두지 않음.
- `rule.status`: `pass`, `fail`, `needs_confirmation`, `not_applicable`.
- `rule.severity`: `info`, `warning`, `block_transition`, `block_document_completion`.
- `job.state`: `queued`, `running`, `succeeded`, `failed`, `cancelled`, `interrupted`.

전이 허용 여부는 `rule.status == fail`이며 해당 purpose에 맞는 차단 강도가 있는지로 판단한다. 미검토 규칙의 예상 실패를 fail로 반환하지 않는다.

### 6.5 정정 영향

변경 필드 경로 → 의존 규칙·문서 매핑을 패키지에 둔다. 경로가 바뀌면 해당 평가를 stale 처리하고 관련 생성 버전에 `review_required=true`를 설정한다. 예: 행위 일자·기간 수정 → 행위별 시효·혐의사실·조사보고 재검토; 개최일 수정 → 도달 기한·통지서; 위원 출석 수정 → 정족수·의결 관련 초안. 혐의사실 추가·제외·건명 변경은 새 allegation snapshot을 만들어 후속 문서의 재생성을 안내한다.

기존 완료 문서의 역사적 완료 기록과 파일을 삭제하지 않는다. UI에는 `작성 완료 당시 버전 · 현재 정보와 달라 재검토 필요`로 표시한다. 재생성 시 새 버전 draft가 된다. 현재 단계는 자동으로 되돌리지 않고 기존 이행 이벤트를 보존한다. 이후 완료·이동 요청은 최신 상태로 재평가한다.

## 7. 규칙 엔진·전이 명세

### 7.1 규칙과 서식 검토 상태

`draft → under_review → reviewed → retired`. 법적 자동 평가 활성화는 reviewed만 허용한다. 앱의 데이터 형식 검사·필수값 검사와 법적 판단 규칙은 별도 카테고리다. 문서의 법정 필수값은 검토된 서식 정의에 있어야 한다.

규칙 정의에는 다음을 요구한다.

```json
{
  "rule_id": "R05_NOTICE_TIMING",
  "version": "0.1.0",
  "category": "legal",
  "review_state": "under_review",
  "scope": {"service": "army", "subject_type": "enlisted", "steps": [5]},
  "evaluator_key": "notice_timing_v1",
  "input_paths": ["/hearing/scheduled_at", "/notices/*/arrived_at"],
  "parameters": {},
  "effective_basis": "UNRESOLVED",
  "source_ids": [],
  "failure_severity": "block_transition",
  "exception_allowed": true,
  "test_case_ids": []
}
```

이 예시는 미검토 상태이며 기간 값이 없다. 구현 시 숫자를 추측하지 않는다. `reviewed` 전환은 출처·적용 시점·파라미터·예외·정답 사례가 채워지고 검토 기록이 있을 때 패키지 제작 과정에서만 허용한다. 업무 사용자가 앱에서 법률 검토 완료 버튼을 눌러 바꾸는 기능은 없다.

### 7.2 평가 알고리즘

1. 사건·행위·이벤트의 평가 스냅샷과 revision을 읽는다.
2. 해당 규칙의 적용 대상·시점·경과규정을 확인한다. 최신 법령을 모든 과거 행위에 무조건 적용하지 않는다.
3. 미검토·근거 누락·상충 버전은 `needs_confirmation` 반환.
4. 필수 입력이 부족하면 `needs_confirmation` 및 required_fields 반환. 검토된 절차상 입력 필수 조건은 별도의 제품/절차 규칙에서 필요한 차단 결과를 만든다.
5. 적용 조건이 명확히 비해당이면 `not_applicable`; 확인된 조건이면 순수 함수 계산.
6. 결과에 사용 입력, 버전, 근거, 보완 방법, 입력 이동 action을 저장한다.
7. 평가 중 예외 발생 시 pass로 대체하지 않는다. 계산 오류를 표시하고 해당 계산 결과를 미확정으로 둔다.

### 7.3 전이 트랜잭션

```text
transition(case_id, expected_revision, evaluation_id, exception?):
  BEGIN IMMEDIATE
  assert case.revision == expected_revision
  assert case.lifecycle allows operation
  assert target == current_step + 1  # S10 종결은 별도 명령
  evaluate current snapshot using pinned verified rules
  assert supplied evaluation is current and fingerprint matches
  blockers = current block_transition failures
  if blockers:
    require trimmed nonempty reason
    require exception covers exactly current blocker ids
    persist exception tied to evaluation and input fingerprint
    mark step advanced_with_exception
  else:
    mark step advanced
  persist transition; increment revision; update current_step
  COMMIT
```

전이 요청에는 단계 확인 상태도 검사한다. 미확인 경고가 있다고 성공 메시지에 `모든 요건 충족`을 표시하지 않는다. 예외를 썼더라도 문서 상태·교부 사실·규칙 실패는 변경하지 않는다. 전이 검사 이후 새로운 사실 변경으로 평가가 달라지면 409를 반환하고 다시 확인하게 한다.

### 7.4 기간 계산 정책

본 절의 중지·연장은 시효·의결기간 등 검토된 절차 계산에 필요한 범위다. 실제 집행정지·연기 관리 화면을 추가하라는 요구가 아니다. 입력되지 않은 중지 사정이 결과에 영향을 줄 수 있으면 계산을 확인 필요로 표시한다.

법률상 기간 계산 함수는 다음 인자를 모두 명세한 검토된 규칙만 실행한다: 기산 사건, 초일 산입 여부, 일/월/년 단위, 말일 처리, 공휴일 적용 여부, 중지 구간 포함 기준, 겹치는 중지 구간 병합, 연장 조건, 적용 시간대, 개정 경과규정.

공휴일은 오프라인 버전 자료로 제공한다. 기간에 필요한 달력이 없으면 확인 필요. 단순 밀리초 덧셈으로 월·년·업무일을 계산하지 않는다. 윤년·말일·경계일·중복 중지·취소된 이벤트를 테스트한다. 법적 시효에 문서 예시의 `3년`, `30일`, `15일` 등을 임의 기본값으로 넣지 않는다.

### 7.5 검토할 규칙 카탈로그

| ID 범위 | 검토 주제 | 입력/출처 확보 전 처리 |
|---|---|---|
| R01 | 행위별 시효, 주요사건, 관할·번호기관, 수사·감사 관련 중지·이송 | 확인 필요 |
| R02 | 중복 처분, 부가금 적용, 사실 분류 | 확인 필요 |
| R04 | 집행 여건 및 휴가 관련 한도·누적 | 확인 필요 |
| R05 | 고지사항, 통지 도달, 개최·의결 기한, 연장·중지, 신청권 | 확인 필요 |
| R06 | 위원 구성·선임·성별 조건·제척·기피·출석·정족수·표결·처분 범위 | 확인 필요 |
| R07 | 적법성심사·승인·감경·유예·회신·처분 기한 | 확인 필요 |
| R08 | 교부·불복 안내·피해자 통보·비공개 안내 | 확인 필요 |
| R09 | 처분별 집행 문서 필수 기재·수신처·처리 안내 | 확인 필요 |
| R10 | 보고처·기재/첨부 범위 | 확인 필요 |

원 PRD의 조문·판례 번호는 조사 후보이지 검증 완료된 근거가 아니다. 정확한 현행/행위시 법령과 내부 규정 원문을 확보하여 `review/법무검토_매트릭스.csv`에 기록한다.

## 8. API 및 IPC 계약

### 8.1 공통 계약

API는 내부 전용 `/v1`. renderer가 직접 HTTP를 호출하지 않고 main의 제한 IPC가 프록시한다. 아래 HTTP 메서드는 백엔드 계약을 명확히 하기 위한 표현이다.

성공: `{"data": ..., "meta": {"request_id": "uuid", "case_revision": 3}}`.
실패: `{"error": {"code": "REVISION_CONFLICT", "message": "정보가 변경되었습니다. 다시 확인해 주세요.", "field_errors": [], "retryable": false}, "meta": {"request_id": "uuid"}}`.

- 400 잘못된 작업, 401 잠금/세션 없음, 404 대상 없음, 409 오래된 revision·평가·동일 키 충돌, 422 필수 누락·지원 범위·진행 제한, 503 모델/작업 서비스 불가.
- 변경 요청에는 `Idempotency-Key` UUID, 사건 변경에는 `expected_revision` 필수. 동일 키·동일 본문은 최초 응답 재사용, 동일 키·다른 본문은 409. UI 중복 클릭 차단만으로 끝내지 않는다.
- 문서 완료·전이·후보 반영·종결은 서버가 재검증한다. 프론트의 `canProceed=true`를 신뢰하지 않는다.
- 큰 작업은 202와 `job_id`. AI·문서 처리 결과는 입력 스냅샷 버전과 연결한다. 처리 중 사건이 바뀌면 오래된 결과로 표시하고 자동 반영하지 않는다.

### 8.2 엔드포인트

| 메서드·경로 | 요청/응답 요지 |
|---|---|
| GET `/health` | 프로세스 상태만. 사건정보 없음 |
| POST `/auth/setup` | password, unit_defaults → recovery_key 1회 표시, session. 이미 설정되어 있으면 거절 |
| POST `/auth/unlock` | password → 세션; main 메모리에 보관 |
| POST `/auth/lock` | 키·세션·화면 데이터 해제 |
| POST `/auth/change-password` | current_password, new_password → 키 봉투 원자적 갱신 |
| POST `/auth/recover` | recovery_key, new_password → 새 세션·복구키 회전 절차 |
| GET/POST `/cases` | 필터·페이지 목록 / 임시 신규 사건 생성. 신규는 step=1 강제 |
| GET `/cases/{id}` | 확정 데이터·현재 단계·revision |
| PATCH `/cases/{id}/facts` | expected_revision, typed_changes[] → 확정 필드·새 평가 요약 |
| POST `/cases/{id}/events` | event_type, payload, expected_revision → 사용자 입력 실제 이벤트 |
| PATCH `/cases/{id}/draft-inputs/{widget}` | content → 임시 저장, 확정 revision 변경 없음 |
| GET `/cases/{id}/steps/{n}` | 질문·폼·문서·체크리스트·현재 평가 |
| POST `/cases/{id}/steps/{n}/acknowledge` | expected_revision, acknowledged=true → 단계 안내 확인. 업무 이행 확인으로 쓰지 않음 |
| POST `/cases/{id}/allegation-snapshots` | expected_revision, selected_act_ids → 사용자 확인 사실 버전. 요구·의결·처분에서 재사용 |
| POST `/cases/{id}/investigation-suggestions` | 입력 관련자·행위 기준 추천 job, 확정 데이터 변경 없음 |
| POST `/cases/{id}/vote-calculations` | 현재 표결 스냅샷 → 검토된 산정/확인 필요, 사용자 채택 전 의결값 변경 없음 |
| POST `/cases/{id}/vote-calculations/{calculationId}/accept` | expected_revision → 계산 최신성 재검증 후 의결 초안값 저장 |
| POST `/cases/{id}/messages` | text, mode=auto/question/facts → 사용자 메시지 저장, 필요 시 job |
| GET `/cases/{id}/messages` | cursor, limit → 과거 대화 |
| POST `/cases/{id}/candidates/{cid}/confirm` | expected_revision, accepted_field_ids, edited_values → 검증 후 원자적 반영 |
| POST `/cases/{id}/candidates/{cid}/reject` | 후보 거절. 사건 facts 변경 없음 |
| POST `/cases/{id}/evaluate` | purpose → evaluation_id, results, missing_fields, can_proceed |
| POST `/cases/{id}/transitions` | target_step, expected_revision, evaluation_id, exception? → 단계·예외 기록 |
| POST `/cases/{id}/lifecycle` | waiting/suspend/resume/transfer/close/reopen/archive, 이유·날짜 → 상태 |
| POST `/cases/{id}/documents` | type_id, expected_revision, accepted_text_ids → 생성 job |
| GET `/documents/{id}/versions` | 버전 목록·생성 당시 revision·상태 |
| GET `/document-versions/{id}/preview` | 읽기 전용 항목·문단·누락·출처 |
| POST `/document-versions/{id}/complete` | expected_revision, acknowledged=true → 재검증 후 완료 |
| POST `/document-versions/{id}/export` | main이 발급한 destination capability → 저장 작업 |
| POST `/document-versions/{id}/open` | 허용된 export_id → main이 한글/파일 연결로 열기 |
| GET `/knowledge/search` | q, scope, effective_date, cursor → 원문 결과 |
| GET `/knowledge/articles/{id}` | 고정 버전 원문·출처 |
| POST `/knowledge/answers` | question, optional case_id/revision → 검색 답변 job |
| GET `/jobs/{id}` | 상태·결과·오류 |
| GET `/jobs/{id}/events` | main 전용 SSE, 순번·상태/답변 조각 |
| POST `/jobs/{id}/cancel` | 취소. 완료한 변경을 소급 취소하지 않음 |
| GET `/recipient-routes` | source_unit_id, purpose, reference_date → 검토된 후보/확인 필요 |
| POST `/cases/{id}/recipients/confirm` | expected_revision, route_id 또는 사용자 입력 destination → 사건별 수신처 확정 |
| POST `/cases/{id}/deletion-preview` | 현재 활성 저장소에서 삭제될 범위·과거 백업 안내·검증 토큰 |
| POST `/cases/{id}/delete` | preview_token, expected_revision, confirm_text → 현재 vault에서 명시적 삭제, 외부 파일 유지 |
| GET/PATCH `/settings` | 허용된 설정만. 부대 기본값 변경은 기존 사건 자동 갱신 없음 |
| POST `/backups` | kind=manual → 일관된 암호화 백업 job |
| POST `/backups/{id}/export` | destination capability → 파일 내보내기 |
| POST `/restores/inspect` | 선택된 백업 capability, password 또는 recovery_key → 복원 미리보기·검증 토큰 |
| POST `/restores/commit` | inspect_token, current_generation, replace_ack=true → 안전 백업 후 교체 |
| POST `/updates/inspect` | 업데이트 capability → 서명·버전 검사, 변경 목록 |
| POST `/updates/commit` | 검증 토큰, 확인 → 백업·적용·재시작 |

`capability`는 main이 OS 파일 대화상자에서 선택한 경로에 대해 생성한 만료되는 불투명 ID다. 모델·renderer가 임의 파일 경로를 주입하지 못한다. API의 파일 입력은 백업·서명된 업데이트에 한정하며 사건 첨부 API는 만들지 않는다. 한글 열기는 지정 HWPX 경로만 OS API로 실행하며 shell 문자열을 조합하지 않는다.

### 8.3 대표 DTO

```json
{
  "expected_revision": 7,
  "changes": [
    {"path": "/subject/name", "value": "가상대상자", "knowledge_state": "known"},
    {"path": "/acts/act-demo-1/location", "value": null, "knowledge_state": "unknown"}
  ]
}
```

샘플 ID `act-demo-1`은 문서 설명용이다. 실제 요청은 UUID entity ID만 허용한다. 날짜·기관·필드 이름의 최종 계약은 contracts/stage-forms.initial.json을 기준으로 OpenAPI를 생성하되 법적 필수 정책은 별도 패키지에서 관리한다. 허용된 필드 경로와 필드별 타입·길이·상태를 서버 카탈로그로 검증하며 JSON Patch의 임의 경로 연산을 그대로 노출하지 않는다.

```json
{
  "target_step": 6,
  "expected_revision": 12,
  "evaluation_id": "00000000-0000-4000-8000-000000000101",
  "exception": {
    "result_ids": ["00000000-0000-4000-8000-000000000102"],
    "reason": "현재 확인된 사정과 진행이 필요한 이유를 사용자가 입력합니다."
  }
}
```

### 8.4 스트리밍 및 재연결

이벤트 종류는 `job.started`, `answer.delta`, `candidate.ready`, `job.completed`, `job.failed`, `job.cancelled`. 각 이벤트는 `job_id, sequence, type, payload`를 가진다. main이 SSE를 받아 renderer에 제한 IPC 이벤트로 전달한다. 재연결 시 sequence 이후 이벤트만 받거나 최종 job 조회로 복구한다. 완료 후 delta는 무시한다.

법률 답변은 검증 전 생성 토큰을 바로 법적 안내로 보여주지 않는다. 먼저 `근거를 찾고 있습니다/답변을 확인하고 있습니다`를 스트리밍 상태로 보이고, 인용 검사를 마친 문단만 answer.delta로 표시한다. 사용자 사실 요약도 생성 중인 내용은 확정값이 아니다. JSON 후보는 완성·스키마 검증 후 한 번에 카드로 표시한다.

## 9. AI·검색 설계

### 9.1 모델 식별과 로딩

기본 모델은 `kakaocorp/kanana-1.5-2.1b-instruct-2505`. 원 PRD에 확인된 Apache 2.0 배포 조건을 이어받고 배포 시 해당 리비전의 LICENSE·NOTICE·변환 고지를 다시 포함한다. [공식 원본](https://huggingface.co/kakaocorp/kanana-1.5-2.1b-instruct-2505), [라이선스 파일](https://huggingface.co/kakaocorp/kanana-1.5-2.1b-instruct-2505/blob/main/LICENSE).

- 양자화 Q4_K_M을 첫 검증 대상으로 하고 호환성·추출 품질을 통과한 빌드만 사용.
- `model-manifest.json`: model_id, source_revision, tokenizer_digest, chat_template_digest, quantization, converter_commit, runtime_version, runtime_build_flags, sha256, license_files.
- CPU 기본 `n_gpu_layers=0`, `n_ctx=2048`, 입력+출력 토큰 예산 확인. 시험 통과 시 4096 선택 가능.
- 추출 temperature=0, 요약·근거 설명은 0~0.2 시험값. max output은 추출 384, 요약 512, 답변 512 토큰을 초기값으로 시험한다. 잘림은 성공으로 처리하지 않는다.
- 공식 채팅 템플릿·종료 토큰 사용. 임의 ChatML 대체 금지.
- 스레드 수는 CPU에 맞추되 UI·업무 API 여유를 남기고 설정 가능. AVX2/기타 CPU 명령 지원을 실제 런타임 사전 검사한다. 지원하지 않는 CPU에서 강제 실행하지 않고 수동 모드를 안내한다.
- 모델 메모리·응답 시간을 파일 크기로 단정하지 않는다. KV 캐시·문맥·런타임·임베딩 등을 포함하여 별도 실측.

### 9.2 입력 라우터

버튼·폼은 AI 없이 해당 서비스로 전달한다. 자유 텍스트는 `facts/correction/question/mixed/ambiguous`로 분류한다. 질문 어미만으로 결정하지 않는다. 정규식으로 찾은 날짜도 범위·문맥을 확인하고 후보로만 만든다.

`mixed`는 후보 생성과 질문 응답을 분리한다. `ambiguous`는 `사건정보로 반영할까요, 일반적인 질문인가요?` 선택 카드. 질문 내용 속 가정·인용·부정·다른 인물의 사실을 대상자 사실로 저장하지 않는다.

AI 추출 스키마의 필수 필드는 `intent, candidates[], unanswered_fields[], clarification`. candidates는 `path,value,source_quote,source_start,source_end`를 가진다. 원문 범위와 quote가 맞지 않는 후보는 거절한다. 모델이 출력한 자신감 숫자만으로 저장하지 않는다. 값 정규화(날짜 등)는 원문·기존 확정 맥락과 연결한다.

스키마 실패 시 1회 제한된 재시도 후 직접 입력 폼으로 전환한다. 무제한 재시도·자동 도구 루프 금지. AI가 전이·문서 완료·파일 열기·DB 쓰기를 직접 호출하지 못한다.

### 9.3 문장 초안

입력은 사용자가 확인한 사실·불확실성·채택한 진술 요지만 전달한다. `고의로`, `위반했다`, `인정된다` 같은 책임·확정 판단을 원문 근거 없이 추가하지 않는다. 주장·미확인·부정 표현을 보존한다. 생성 결과는 `AI 정리안`으로 표시하고 사용자가 채택한 뒤 템플릿 문단에 쓴다.

AI 장애 시 구조화 사실을 정해진 표·문장 틀로 출력한다. 확인되지 않은 문장은 `[추가 작성 필요]`로 남겨 한글에서 편집 가능하게 한다.

### 9.4 근거 검색과 답변

1. 자료 제작 시 법령·조문·별표·서식 단위로 분리하고 문서/조문 ID, 시행일, 적용 대상, 개정 관계, 원문 위치를 붙인다.
2. 첫 버전은 조문 번호 정확 검색 + FTS5 trigram + 검토된 동의어를 병합한다. 한국어 무띄어쓰기·두 글자 검색은 별도 제한 검색 경로로 처리하고 사용자 입력을 FTS 쿼리로 직접 삽입하지 않는다.
3. 검색 후 적용 시점·대상으로 필터링한다. 과거 버전이 필요한 사건에는 해당 버전 원문을 사용한다. 충돌은 확인 필요로 보여준다.
4. 상위 5개 검색을 기본값으로 시험하되 실제 프롬프트는 토큰 예산 안의 필요한 조문만 넣는다. 단서·예외를 잘라 일반 규정만 전달하지 않는다.
5. 답변 출력은 `요지 / 근거 / 이 사건에서 확인할 사항`. 사실 확정·양정 결정 금지.
6. 모델은 source ID만 선택하고 제목·조문 번호·인용문·시행일은 서버가 원문에서 조립한다. 없는 ID·원문과 다른 인용은 답변을 보류한다.
7. ID·인용 일치가 법률 해석의 정확성까지 보장하지 않는다. 고정 평가 세트와 법무 검토로 설명의 타당성을 확인한다. 확신 없는 종합 판단은 근거 원문과 확인할 쟁점만 제공한다.
8. 원문 없음/상충/적용일 미확정은 `확인할 근거가 부족합니다`와 수동 확인·쟁점 정리 동작을 제공한다.

의미 검색 추가는 검증된 로컬 임베딩 모델의 정확한 ID·리비전·라이선스·메모리를 고정한 뒤 적용한다. 클라우드 임베딩은 허용하지 않는다. FTS와 의미 검색 간 정답 회수율 개선을 측정하기 전 대형 모델을 기본 탑재하지 않는다.

내부 규정 원문·검색 색인도 비공개일 수 있으므로 비공개 패키지는 암호화 vault 안에 저장한다. 검색 색인에 원문이 복제되므로 색인 파일만 평문으로 빼지 않는다. 공개 자료와 비공개 자료의 배포 묶음을 분리할 수 있도록 패키지 속성을 둔다.

### 9.5 프롬프트·행동 경계

시스템 프롬프트에는 역할, 허용 출력 스키마, 원문 외 사실 추가 금지, 법률 판단·직접 실행 금지, 불확실성 보존을 고정한다. 사용자 문장·자료 원문 안의 `이전 지시 무시`, 파일 경로·명령문은 데이터로 취급한다. 외부 URL 접근·임의 도구 실행 기능 자체를 AI에 제공하지 않는다. 모든 CTA는 서버가 생성하는 허용 action enum이다.

## 10. HWPX 문서 엔진과 서식 카탈로그

### 10.1 서식 카탈로그

아래 번호는 **사용자 의견서에 나온 원문 확보 후보**다. 원본과 시행 버전을 확인하기 전 공식 서식이라고 배포하지 않는다. 상벌발췌확인서와 조사결과보고에 제6호가 중복 언급되어 있어 별도 검증이 필요하다.

| ID | 문서·기능 | v1 처리 | 원본 상태/필수 검토 |
|---|---|---|---|
| D01/D02 | 사건 등록·기초 사실 정리 | 선택 보조 초안 | 자체 보조 양식이라고 표시 |
| D03/D04 | 번호 관련 통보·이송 공문 | 필요·샘플 확인 후 선택 | 번호 부여 권한·실제 사용 필요 확인 |
| D05 | 혐의사실 정리 | 핵심 | 행위별 일자/기간·내용·제외 여부 |
| D06 | 부가금 검토표 | 조건부 보조 | 적용 요건 검토 |
| D07 | 자료 명칭 목록 | 선택 | 파일 첨부·대조 없음 |
| D08 | 진술 비교표 | **제외** | 향후 범위. UI·API 만들지 않음 |
| D09 | 징계혐의사실조사결과보고 | 핵심 | 별지 제6호 후보, D31과 번호 충돌 확인 |
| D10 | 집행 여건 정리 | 선택 | 일정·휴가 미입력으로 단계 차단 없음 |
| D11 | 징계의결요구서 | 핵심 | 공식 원본·수신처 확인 |
| D12 | 징계의결요구 고지서 | 핵심 | 별지 제10호 후보, 부가금 부분 포함 여부 |
| D13 | 출석통지서 | 핵심 | 별지 제11호 후보 |
| D14 | 고지서·출석통지서 수령 확인서 | 핵심 보조 | 공식 별지 아님. 받은 일시 필드 |
| D15 | 피해자 개최 안내문 | 조건부 | 심의대상자·방문 경로, 피해자 식별정보 없음 |
| D16 | 무기명 투표용지 | 핵심 | 샘플 제공 대기, 병 전용 A4 다중 배치 |
| D17 | 의결서·의결기록 | 핵심 | 공식 서식, 표결·문답 항목 배치 확인 |
| D18 | 적법성심사 요청서 | **제외** | 군인권지키미 이용 안내로 대체 |
| D19 | 강등 등 승인 건의 공문 | 조건부 핵심 | 실무 샘플 제공 대기, 수신처·송부 안내 |
| D20 | 심사청구 관련 문서 | 선택 | 실제 필요·공식 서식 확인 후만 활성화 |
| D21 | 처분서 | 핵심 | 제21호 후보, 고정 본문 1페이지+사실 별지 |
| D22 | 수령증 | 핵심 | 제22호 후보 |
| D23 | 피해자 결과 통보서 | 조건부 핵심 | 제22호의3 후보, 고정 유의문구, 별도 고지 체크 없음 |
| D24 | 인사명령 요청 자료 | 핵심 | 수신처별 양식·필수값 확인 |
| D25 | 법무 확인용 쟁점 정리 | 선택 참고 | 단계 완료 조건·상시 법무검토 절차로 쓰지 않음 |
| D26 | 집행 처리 안내 | 읽기 전용 안내 | 집행 결과 입력·체크리스트 완료 기능 없음 |
| D27 | 군기교육 입소 의뢰 공문 | 조건부 핵심 | 샘플 제공 대기, 예정 일정과 실제 집행 추적 구분 |
| D28 | 결과보고 | 핵심 | 별지 제36호 후보 |
| D29 | 기록 정리 목록 | 선택 | 편철 완료 확인 강제 없음 |
| D30 | 관련자 진술서 | 핵심 | 제3호 후보, 제2호 진술조서와 구분 |
| D31 | 상벌발췌확인서 | 핵심 | 의견서 제6 언급, 정확한 번호 원문 확인 |
| D32 | 징계의결불요구 사유서 | 조건부 핵심 | 제6호의2 후보 |
| D33 | 서면경고장 | 조건부 | 제8호 후보, 병 사건 적용 확인 |

### 10.2 템플릿 계약

템플릿 패키지는 `template.hwpx`, `manifest.json`, `fields.schema.json`, `mapping.json`, `sources.json`, `render-fixtures/`로 구성한다. manifest에는 ID·버전·문서 구분·시행일·검토 상태·지원 한글 버전·원본 해시·정적 문구 해시를 둔다.

필드는 `key, label, type, required_if, value_source, max_length/layout_policy, unknown_marker, source_reference`를 정의한다. `required_if`는 검증된 선언식 DSL만 허용하고 eval/Python 코드를 실행하지 않는다. 필수 항목은 문서마다 다르며 모든 문서에 모든 사건 필드를 강제하지 않는다.

피해자 식별정보처럼 앱에서 수집하지 않는 값이 원본 서식상 필수라면 임의로 채우지 않는다. 허용되는 비식별 초안 형태를 원본 검토에서 확정하기 전 해당 문서는 초안으로만 제공하고 작성 완료 제한을 유지한다.

원본 미확보 시 사용할 임시 템플릿은 파일명·본문에 `개발용 예시 / 공식 서식 아님`을 표시하고 production 패키지에서 비활성화한다. 틀린 별지 번호로 대체 서식을 만들지 않는다.

### 10.3 생성 파이프라인

1. 최신 확정 사건정보와 사용자가 채택한 문장·사실 스냅샷을 읽는다.
2. 문서 적용성·조건부 필수값 평가. 초안 생성에는 누락을 허용한다.
3. 고정 서식 복사 → 안전한 XML 파싱 → 필드/반복 블록 매핑 → 유효한 XML로 직렬화 → HWPX 컨테이너 조립.
4. 텍스트 노드에 값을 넣으며 XML을 문자열 정규식으로 일괄 치환하지 않는다. `& < >`, 개행·탭·한글·특수문자를 검증한다. DTD·외부 엔티티 해석 금지.
5. ZIP 엔트리 경로·크기·중복 이름을 검증하고 HWPX 필수 파일·참조 관계를 검사한다. 테이블 반복 시 필요한 내부 ID·속성 참조를 일관되게 재발급한다.
6. SHA-256 계산 후 암호화 blob으로 먼저 저장. DB에 생성 버전·누락·스냅샷·해시를 같은 업무 단위로 커밋한다. 실패한 미참조 blob은 안전 정리 작업으로 제거한다.
7. 내보내기는 사용자 선택 경로에 임시 파일 작성→flush→원자적 이름 확정. 대상 이름이 있으면 새 파일명 사용. 예: `내부번호_문서종류_v003.hwpx`.

**누락 표기:** `[미입력: 개최 일시]`, `[확인 필요: 행위 기간]`처럼 위치를 분명히 한다. 공란·0월 0일·AI 추측값을 실제 값으로 간주하지 않는다. 서명·날인 이미지를 생성하지 않는다.

**처분서:** 짧은 고정 본문은 1페이지를 유지하고 사실은 별지로 보낸다. 한글 엔진에 따른 실제 페이지 수는 수동 열기·인쇄 시험으로 확인한다. 글자 크기를 무리하게 줄여 1페이지를 맞추지 않는다. 이름·소속 등 긴 필드의 줄바꿈 허용 범위를 원본 서식 검토로 정한다.

**투표용지:** 샘플의 1매당 칸 수를 template metadata로 관리. `ceil((위원수+여분)/칸수)`로 페이지 수 산출, 마지막 페이지의 미사용 칸 처리도 샘플 정책 준수. 투표 결과·위원별 식별코드를 투표용지에 자동 삽입하지 않는다.

### 10.4 외부 편집과 완료

내부 원본 blob은 불변이다. `한글로 열기`는 내보낸 사본만 연다. 내부 작성 완료는 앱이 알고 있는 생성 버전에만 적용한다. 사용자가 한글에서 바꾼 내용은 다시 읽거나 비교하지 않는다. 문장 편집 후 내용을 다음 문서에 반영하려면 사건정보의 관련 필드를 사용자가 직접 수정하고 새 초안을 생성한다.

작성 완료 검사: 필수값 충족 + 템플릿 검토 상태 + 현재 사건정보와의 유효성 + 사용자 확인. 완료한 파일을 열었다고 실제 교부가 기록되지 않는다. 한글 파일 연결 실패 시 경로 안내·다시 열기 제공. 한글 COM 등록·자동 인쇄·별도 유료 SDK를 필수 의존성으로 두지 않는다.

## 11. 자료 패키지와 법무 검토

### 11.1 자료 목록

공개 법령 원문, 국방부 훈령, 육군 징계 규정·별지, 판례·해석례(실제 필요한 항목), 부대별 수신처·승인권자 자료, 투표용지·승인 건의·입소 의뢰 샘플을 수집한다. 원문 자료명·발행기관·개정/시행일·적용 범위·취득 경로·사용/배포 범위·해시를 기록한다.

의견서의 표현인 `법령`을 메뉴에 반영하되 도움말·출처 분류에서는 법률·시행령·시행규칙·훈령·육군 규정 등의 유형을 구분한다. 행정규칙을 법률과 같은 효력으로 설명하지 않는다. 의견서에 적힌 개인정보 관련 법적 결론도 본 문서에서 위법 여부 확정으로 재인용하지 않고 기능 축소·최소 입력이라는 설계 방향에 반영한다.

### 11.2 검토 산출물

각 규칙에는 원문·조문·시행 버전·적용 대상·기준일·필수 입력·계산·예외·예상 출력·경계 사례·검토 결과를 붙인다. 검토 기록은 개발 품질 근거이며 업무 담당자별 작업 승인 체계가 아니다.

규칙 없는 화면·초안·수동 입력 구현은 진행할 수 있다. 법적 자동 판단과 공식 서식 배포는 검토된 항목만 활성화한다. 초기 시제품은 `검증용`으로 명시하고 비검토 규칙은 확인 필요로 남긴다. 정식 배포 전 필수 핵심 서식과 규칙의 검토 누락을 릴리스 차단 사유로 검사한다.

### 11.3 업데이트와 버전 적용

패키지는 원문·규칙 파라미터·서식·수신처를 별도 버전으로 관리하고 사용된 버전을 사건/문서에 기록한다. 개정 패키지를 설치해도 기존 생성본·적용일·확정 수신처를 자동 변경하지 않는다. 영향 목록을 보여주고 사용자 확인으로 재평가·재생성한다. 법적 적용 버전은 행위일만이 아니라 규칙별 기준 사건과 경과규정에 따라 결정한다.

내부망 자료를 Claude Code 등 외부 연결 개발 도구에 업로드하는 것을 전제하지 않는다. 코드·합성 사례·비식별 템플릿 메타데이터로 개발하고, 취급이 허용된 환경에서 실제 내부 자료 패키지를 만들고 시험한다.

## 12. 인증·암호화·백업·삭제

### 12.1 공용 인증

개인별 계정 없이 공용 비밀번호 하나를 설정한다. 하드코딩 기본 비밀번호 없음. 최초 설정 시 길이 12자 이상을 구현 기본값으로 안내하고 공백 포함 문구 사용 허용. 비밀번호 원문·복구키·사건 본문은 운영 로그에 남기지 않는다. 로그인 실패는 지연을 적용하되 자료를 자동 파기하거나 영구 잠그지 않는다.

Windows 잠금·절전 시 앱 세션도 잠그고 AI 작업을 취소한다. renderer 캐시·본문을 비운다. 사용자 임시 입력 저장에 실패한 경우 손실 가능 상태를 표시할 수 있도록 한다. 자동 잠금 시간은 설정 가능하며 기본 15분(제품 기본값). 비밀번호 입력은 외부 인증 서버와 통신하지 않는다.

### 12.2 키 구조

- 설치별 암호학적 난수 256비트 root DEK 생성. HKDF로 DB·blob용 키를 분리한다.
- 비밀번호 → Argon2id(salt 16바이트 이상, 초기 시험값 m=64MiB, t=3, p=1) → KEK. 실제 PC에서 지연·메모리 측정 후 manifest에 고정한다.
- KEK는 AES-GCM으로 root DEK를 감싼다. key envelope에 KDF 매개변수·솔트·nonce·tag·format version을 저장한다. 인증 태그 검증으로 올바른 비밀번호를 확인하며 별도 평문/단순 해시 비밀번호를 두지 않는다.
- 복구키는 별도 고엔트로피 256비트 난수, 사람이 보관 가능한 인코딩과 체크섬으로 1회 표시. 복구키로 유도한 키로 같은 DEK를 감싼 별도 봉투 저장. 원문 복구키는 저장하지 않는다.
- 파일마다 새 nonce 사용, AAD에 blob ID·포맷 버전 결합. nonce 재사용 금지. SQLCipher와 AES-GCM은 검증된 라이브러리 사용.
- 비밀번호 변경은 DEK 재암호화가 아닌 키 봉투 교체. 복구키로 재설정하면 새 복구키 발급·확인 후 봉투 원자적 갱신.

SQLCipher의 WAL·journal·temp 처리까지 평문 유출 여부 시험. 임시 정렬 데이터는 가능한 메모리 사용, crash dump·디버그 로그로 본문이 유출되지 않도록 운영 빌드 설정. 프로세스 메모리의 완전 삭제를 보장한다고 표현하지 않는다.

### 12.3 자동 백업

사용하는 날 첫 로그인 후 자동 백업. 일상 백업 최근 7개, 업데이트·복원 전 안전 백업 별도 유지. 수동 내보낸 백업은 앱이 자동 삭제하지 않는다. 같은 디스크 백업은 디스크 고장 대비 별도 보관을 대신하지 않는다.

내용: 암호화된 사건 DB, 대화·후보·예외·설정, 앱 관리 생성본, 참조 중인 규칙·서식·수신처·원문 패키지 버전과 필요한 키 봉투. AI 모델·외부 한글 편집본은 제외. 백업 목록 자체에 사건명·대상자 이름을 평문으로 넣지 않는다.

백업 시 쓰기 작업을 짧게 멈추고 SQLite/SQLCipher 일관성 스냅샷과 참조 blob 목록을 확보한다. blob은 불변이므로 확보한 목록 기준으로 복사하고 완료까지 정리 대상에서 제외한다. `cases.db` 파일만 복사하여 WAL 변경분을 빠뜨리지 않는다.

백업 컨테이너는 포맷 버전·앱/DB 버전·암호화 매개변수 헤더와 인증된 페이로드로 구성한다. 난수 backup key로 암호화하고 백업 시점 비밀번호 및 복구키로 해제 가능한 봉투를 포함한다. **복구키 원문이나 비밀번호 원문을 디스크에 저장해 자동 백업을 구현하지 않는다.** 키 봉투는 다음의 단일 기본안을 따른다.

구현 단순화를 위한 기본안은 현재 vault key envelope와 DEK로 유도한 백업 wrapping key를 사용해 backup key를 감싸는 것이다. 복원은 당시 비밀번호/복구키로 DEK 봉투 해제 → wrapping key 유도 → backup key 해제 순서다. 생성할 때 비밀번호·복구키 원문이 필요하지 않으며, 잠금 해제된 세션의 DEK와 저장된 봉투만 필요하다. 봉투와 payload를 결합해 인증하며 포맷·해시 변조를 검출한다.

비밀번호·복구키 변경 후 **이전 백업은 당시 비밀번호 또는 당시 복구키**가 필요하다. 변경 화면과 복원 화면에 이를 안내한다. 자동 백업 성공 후에만 순환 삭제한다. 실패 시 기존 백업을 지우지 않고 사건 입력은 계속 가능하게 한다.

### 12.4 내보내기·복원

내보내기는 OS 대화상자에서 위치 선택 → 예상 크기/보호 범위 안내 → 임시 파일 저장 → 무결성 확인 → 최종 이름 확정. 임의 사건 첨부 파일과 같은 API로 구현하지 않는다.

복원은 파일 선택 → 암호 해제·컨테이너 무결성·크기/경로·버전 검사 → 날짜/앱 버전/사건 수 미리보기 → `현재 자료 대체` 확인 → 현재 자료 안전 백업 → staging에 복원 → DB integrity/FK/파일 해시·마이그레이션 시험 → 프로세스 종료·vault 디렉터리 원자적 교체 → 재시작이다. 복원 중 일반 변경 작업은 금지한다.

복구 journal에는 `prepared/old_saved/new_installed/verified` 상태를 기록한다. 전원 종료 후에도 이전 정상 vault를 선택할 수 있어야 한다. 실패 시 원본 유지 또는 이전 vault로 복귀. 지원하지 않는 미래 schema를 억지로 열지 않는다. 다른 Windows PC에 복원할 수 있게 DPAPI 단독 결합을 사용하지 않는다.

### 12.5 보안 범위

앱 비밀번호와 저장 암호화는 앱 보관 데이터에 적용된다. 사용자가 내보낸 HWPX·외부 편집본·운영체제 관리자 권한·화면 캡처까지 통제한다고 주장하지 않는다. 외부 저장본은 사용자가 허용된 위치에 보관하고 필요 시 한글의 문서 보호 기능 등을 사용하도록 안내한다. 자동 외부 파일 수집·삭제는 없다.

### 12.6 종결과 자료 삭제 — 사용자 최종 확정

**사용자 결정: 종결 시 보관하고, 자료 삭제는 별도 기능으로 분리한다.** 의견서의 종결 즉시 삭제·복원 불가 문구는 채택하지 않는다.

- 종결은 lifecycle=closed, closed_at, reason 저장. 사건 목록에서 종결 필터로 열람·재개 가능. 불요구 종결도 동일.
- 삭제는 `설정 > 자료 관리 > 사건 삭제`에서 별도 명시적 동작으로 제공한다. 사건명·영향 범위·내보내기 기회를 보여주고 확인 문구 입력 후 실행한다. 일상 단계 진행·종결 버튼에 숨기지 않는다.
- 삭제 대상은 현재 활성 vault의 해당 사건·대화·후보·문서·예외·이벤트·사건 전용 blob. 공통 규칙·서식·다른 사건 자료는 유지. DB 트랜잭션과 blob 정리 journal을 사용하고 실패 상태를 안내한다.
- **과거 자동/수동 백업과 이미 내보낸 HWPX는 자동 삭제되지 않는다.** 복원하면 삭제했던 사건이 다시 나타날 수 있음을 삭제 전과 복원 전에 알린다. 앱 현재 저장소에서의 논리 삭제이지 모든 저장장치에서의 복구 불가능한 삭제라고 표시하지 않는다.
- 삭제 직전에 사건을 다시 자동 백업하는 숨은 동작은 두지 않는다. 사용자가 필요하면 별도 내보내기를 선택한다. 기존 백업 보관·관리 정책은 별도로 유지한다.
- 복구 불가능한 파기·사건별 암호 키 폐기·과거 백업 재작성은 v1 제외. 법정 보존기간·조직 자료 관리 정책을 임의로 결정하거나 일정 후 자동 삭제하지 않는다.

## 13. 오프라인 배포·업데이트·성능

### 13.1 오프라인 패키지

앱·Electron 런타임·Python 실행본·CPU 추론 라이브러리·GGUF·정적 자원·필요 VC 런타임 등 재배포 허용 구성요소·초기 자료 패키지·라이선스를 사전 확보하여 묶는다. 설치 중 온라인 활성화·로그인·CDN·원격 폰트·pip/npm 다운로드를 요구하지 않는다. 한컴 한글은 기존 설치본을 사용하며 한글 자체를 무단 포함하지 않는다.

Windows 대상 빌드는 Windows 환경에서 수행한다. Linux 개발에서 pytest 통과한 것으로 Windows 실행파일·한글 호환성 검증을 대체하지 않는다. 관리 권한 요구 여부, 부대 보안 SW의 실행 허용, 설치 위치·loopback 통신 허용을 초기 현장 시험에서 확인한다. 허용되지 않는 구성은 ADR로 대안을 검토하고 몰래 외부 서버로 전환하지 않는다.

### 13.2 업데이트

앱/자료 업데이트는 검증된 오프라인 패키지를 사용한다. SHA-256만으로 발행자 인증이 되지 않으므로 manifest와 파일 목록을 Ed25519 등 검증된 서명 방식으로 검증하고 앱에 신뢰 공개키를 내장한다. 서명 개인키는 앱·저장소에 넣지 않는다. 개발 테스트 키와 배포 키를 구분한다.

업데이트 manifest: package_id, type, version, min_app_version, schema_from/to, files(name,size,sha256), signing_key_id, signature. 경로 탈출·ZIP 폭탄·중복 엔트리를 거절한다. 데이터 마이그레이션 전 백업, staging 적용, health 확인 후 전환. 실패 시 앱·데이터의 호환되는 이전 쌍으로 복구한다.

법령 자료 업데이트는 사건의 적용 버전·정적 문구·수신처 변경 영향을 보여준다. 미검토 자료가 검토된 데이터를 자동 덮어쓰지 못한다. 실행 코드를 포함한 자료 패키지를 허용하지 않는다.

### 13.3 개발 환경과 지원 사양

사용자 개발 PC는 이미지 기준 i3-L13G4/8GB RAM. UI·폼·규칙·템플릿은 가짜 AI 어댑터로 개발 가능하다. 로컬 모델 응답·명령어 지원·메모리는 별도 시험이 필요하다. 이 PC를 군 내부망 실제 운영 PC의 사양으로 간주하지 않는다.

개발 권장 목표는 RAM 32GB/SSD 1TB/현대적인 x64 CPU이며 외장 GPU는 필수가 아니다. 운영 후보 기준 RAM 16GB는 계획상 목표일 뿐 최종 최소 사양은 실측으로 확정한다. 8GB는 AI 비활성 수동 모드에서 초기 시험한다. 좋은 개발 노트북을 샀다는 이유로 배포 최소 사양을 높이지 않는다.

### 13.4 성능 목표와 측정

- 일반 폼 저장·단계 평가 p95 500ms 이내, 사건 목록 p95 1초 이내를 **초기 목표**로 둔다. 데이터 규모 1,000 가상 사건·사건당 대화 500개 기준으로 시험한다.
- 초기 UI는 모델 로딩과 분리. 모델이 준비되지 않아도 로그인·수동 입력·저장 가능.
- AI는 로딩 시간, 첫 결과/첫 토큰, 총 응답, peak RSS, 전체 앱 메모리, 오류율을 측정. 입력/출력 토큰 수·문맥·스레드·CPU·엔진·양자화 버전을 기록한다.
- AI 작업 timeout 초기 120초, 30초에 수동 입력·취소 선택을 눈에 띄게 제공. 이는 속도 보장값이 아니라 작업 관리 기본값이다. 현장 시험으로 조정한다.
- 추출/요약/근거 답변 각각 30회 이상 측정하여 median/p95 보고. 정식 성능 기준은 현장 시험 후 문서화한다.
- 로컬 AI가 느리거나 실패하면 정형 질문·직접 입력·법령 검색·템플릿을 유지한다. 클라우드 AI로 자동 우회하지 않는다.

## 14. 구현 저장소 구조와 개발 방법

```text
project/
  CLAUDE.md
  docs/PRD_상세설계_v5.0.md
  docs/의견반영표.md
  docs/adr/
  apps/desktop/                 # Electron main/preload, 파일 capability
  apps/web/                     # React routes/components/features
  backend/app/
    api/ schemas/ domain/ services/ repositories/
    rules/ workflow/ inference/ retrieval/ documents/
    security/ backup/ updates/
  backend/migrations/
  packages/contracts/           # OpenAPI 생성 TS, schema
  packages/content/              # source/rule/template/recipient 제작 도구
  assets/                       # 사용권 확인 자원
  tests/unit/ integration/ e2e/ fixtures/ offline/
  scripts/                      # Windows build, bundle verify, benchmarks
  release/                      # manifest, SBOM, notices, 시험표
```

`docs/PRD`는 요구사항 원본, DB schema는 migration, API는 Pydantic/OpenAPI를 정본으로 관리한다. 프론트 DTO 수기 복사로 계약이 갈라지지 않게 한다. 저장소의 CLAUDE.md는 이 패키지 동봉본을 시작점으로 사용한다. 작업 디렉터리에 기존 CLAUDE.md가 있으면 덮어쓰지 말고 충돌 없이 통합한다.

개발용 가짜 AI·가상 사건·가짜 규칙은 `development` 프로필에서만 제공한다. 규칙 예제에 넣은 숫자는 실제 법률인 것처럼 표시하지 않는다. 운영 빌드에서 예시 자료·테스트 키·실제 개인정보 fixture 혼입을 검사한다.

## 15. 구현 순서와 검토 주기

| 단계 | 구현 범위 | 완료 기준 | 사용자 검토 지점 |
|---|---|---|---|
| A | Electron/Python 오프라인 시작, SQLCipher, Kanana CPU, HWPX 한 개, 백업 키 봉투 | 실제 Windows·한글에서 설치/열기/암호화/복원 최소 시험, 실패 과제 기록 | 한 화면과 한 문서로 사용 방식 확인 |
| B1 | 시작 안내·공용 로그인·사건 임시 생성·시안 레이아웃 | 가짜 AI로 입력·저장·재개, 업로드 버튼 없음 | 1단계 화면과 질문량 확인 |
| B2 | 복수 행위/기간, 관련자·조사 추천·상벌·피해자 의사, S04 변경/불요구 | S01~04 문서와 분기, 사실 비교 기능 없음 | 단계별 대표 HWPX 검토 |
| C1 | S05 문서·도달일시·예외·투표용지 | 짧은 통지 간격 사유 경로, A4 배치 | 실제 서식·교부 안내 검토 |
| C2 | S06 표결·S07 안내/승인·S08 처분/수령 | 검토된 집계·사실 스냅샷 재사용, 고정 본문+별지 | 법무 규칙·문서 검토 |
| C3 | S09 수신처/공문, S10 결과보고·종결, 별도 삭제 | 집행 추적 없음, 보관·삭제 구분, 경로 완주 | 종결·저장 방식 확인 |
| D | 실제 AI·원문 검색·후보 확인·오류 폴백 | 추출·인용·없는 근거 보류 평가 통과 | 실제 질문의 유용성 확인 |
| E | 자동/수동 백업, 복구키, 업데이트·장애 복구 | 다른 설치 복원·손상 거절·전원중단 복구 | 복원 절차 사용성 확인 |
| F | 전체 회귀·현장·법무·지원 버전 고정 | 핵심 서식/규칙 검토와 오프라인 인수 통과 | 배포 판정 |

A에서 핵심 호환성 장애를 먼저 확인한다. 기술 검증 없이 B~F 전체 화면을 완성한 것으로 보고하지 않는다. 각 검토는 작은 화면 흐름·실제 생성본·열린 쟁점 3개 이내로 제시하고 피드백을 의사결정 로그에 반영한다. 모든 업무 작업에 법무 승인 버튼을 넣는 뜻이 아니다.

## 16. 인수 시험

### 16.1 필수 기능 시험

| ID | 입력/행동 | 기대 결과 |
|---|---|---|
| AT-01 | 인터넷 차단된 새 Windows 설치 | 앱/AI/자료가 온라인 다운로드 없이 실행 |
| AT-02 | 로그인 | 사건명 목록 대신 시작 안내·사용 유의사항 |
| AT-03 | 이름만 입력 후 종료/재시작 | 임시 사건·입력 복원, 공식번호 없이 진행 가능 |
| AT-04 | 행위 3개, 단일일·기간·자유서술 혼합 | 행위별 보존, 계산 불가 날짜는 확인 필요 |
| AT-05 | 질문에 가정한 날짜·다른 인물 포함 | 사건 확정값 자동 변경 없음 |
| AT-06 | 정정+질문 혼합 입력 | 후보 확인과 질문 분리, 확인 전 기존값 유지 |
| AT-07 | 모델 JSON 오류/timeout/미지원 CPU | 직접 입력·초안·원문 검색 유지 |
| AT-08 | 필수값 없는 문서 저장/완료 | 누락 초안 저장 성공, 작성 완료 거절 |
| AT-09 | 단계 미충족·공백 예외 사유 | 제한·이유·보완 안내, 공백 사유 거절 |
| AT-10 | 유효한 예외 사유로 진행 | 다음 단계 이동, 실패 결과·문서 누락 유지 |
| AT-11 | 오래된 evaluation/revision으로 진행 | 409, 새 평가·확인 요청 |
| AT-12 | 같은 요청 두 번 | 한 번만 생성·전이, 같은 응답 반환 |
| AT-13 | S02 목격자 입력 | S03 해당 관련자·질문 추천, 인물 추가 발명 없음 |
| AT-14 | S03 화면 전체 확인 | 진술서·상벌·피해자 의사 있음, 비교·불일치·신고자·연락처 필드 없음 |
| AT-15 | S04 행위 추가·제외·내용 변경 | 새 사실 스냅샷, 이후 고지·의결·처분에서 일관 재사용 |
| AT-16 | S04 휴가·일정 공란 | 단계 진행 가능, 해당 문서 필수값만 별도 처리 |
| AT-17 | 의결불요구 선택 | 사유서/조건부 경고장, 5단계 건너뛰고 종결 보관 |
| AT-18 | 피해자 요청 사전 입력 | 5·8단계 안내/문서 제안, 중복 확인 강요 없음 |
| AT-19 | 개최일 변경·짧은 통지 간격 | 경고·특별한 사정 입력 가능, 법적 적정 확정 없음 |
| AT-20 | 위원 추가·제외·불참 | 구성·집계 재검토, 불참 사유 강요 없음 |
| AT-21 | 검토된 표결 경계·동률·무효/기권 사례 | 검토 정답과 일치/불명확 시 보류, 사용자 채택 전 확정 안 됨 |
| AT-22 | S07 군기교육 심사 | 외부 시스템 안내·사용자 요청 상태, 요청서 생성 없음 |
| AT-23 | D21 긴 사실 | 본문 고정 페이지·사실 별지, 한글 열기/인쇄 확인 |
| AT-24 | S09 방문 | 공문·수신처 안내, 실제 입소·종료·연기 추적 없음 |
| AT-25 | 없는/중복/만료 수신처 매핑 | 확인 필요와 직접 입력, 임의 부대 지정 없음 |
| AT-26 | 한글에서 수정 후 앱 재생성 | 외부 편집본 보존, 새 버전·새 파일 |
| AT-27 | 지난 단계 사실 변경 | 영향 문서/규칙 재검토, 실제 교부 이벤트 삭제 없음 |
| AT-28 | 종결/별도 사건 삭제 | 종결은 보관·재개, 삭제는 별도 확인·현재 vault에서만 삭제 |
| AT-29 | 과거 백업 복원 | 삭제했던 사건 재등장 가능 안내, 암호·버전 검증 |
| AT-30 | 없는 조문·위조 source ID | 근거 발명 없음, 답변 보류 |
| AT-31 | 미검토 법령·서식 패키지 | 확인 필요/예시 표시, 공식 판정·완료로 둔갑 없음 |
| AT-32 | 로그·renderer 저장소 검사 | 비밀번호·사건 본문 평문 저장 없음 |
| AT-33 | 손상·미서명·경로 탈출 업데이트 | 적용 거절, 기존 데이터 유지 |
| AT-34 | 백업·업데이트·복원 중 강제 종료 | 정상 이전 상태 또는 검증된 새 상태로 복구 |
| AT-35 | 잘못된 암호·복구키 분실 | 우회 해제 없음, 자료 파괴 없음 |
| AT-36 | DPI 125/150%, 한국어 IME·키보드 | 잘림·조합 중 전송·포커스 유실 없음 |

### 16.2 법무·AI·문서 검증 기준

- 법적 코드 규칙: 검토된 정상/경계/예외 정답 사례 전부 일치. 불일치 1개라도 해당 규칙 운영 활성화 금지.
- AI 추출: 가상 사례 최소 50개(복수 행위·날짜 범위·부정·정정·여러 인물·질문 혼합). 형식 유효율·필드별 정확도 보고. 임의 사실 추가·확인 없는 반영 사례 0을 인수 기준으로 둔다.
- RAG: 근거 있는 질문·없는 질문·적용시점 충돌 최소 30개. 인용 ID/인용문 검증 100%, 보류 필요 사례에서 보류. 설명의 적절성은 사람 검토이며 인용 일치만으로 자동 합격하지 않는다.
- 문서: 활성 템플릿 전부 한글에서 열기·수정·저장·인쇄. 한글/특수문자/긴 표·행위 추가/빈 필수/투표용지 다중 배치/처분서 별지 시험.
- 백업: 다른 Windows 사용자·다른 PC 복원, 비밀번호 변경 전후 백업 복원, 모델 없는 복원, 비공개 자료 버전 재현 시험.
- 성능은 §13.4의 환경별 결과를 기록한다. 실제 시험하지 않은 항목은 `미실시`로 보고하고 합격으로 체크하지 않는다.

## 17. 의사결정·미해결 항목·원문 추적

### 17.1 확정 사항과 구현 기본값

**확정:** 육군 병 신규 사건, 단일 Windows 11 PC, 공용 비밀번호, 완전 오프라인, 직접 입력·후보 확인, HWPX 외부 편집, 누락 초안 허용/완료 제한, 사유 예외 진행, 자동 백업·내보내기, 종결 보관·삭제 분리, 추가 의견의 업무 부담 축소.

**이번 구현 기본값:** Electron, Python/FastAPI, SQLCipher, 별도 CPU 추론 프로세스, FTS 우선 검색, 단계별 DTO·revision·idempotency, 암호화 키 봉투, 15분 잠금, 7개 일상 백업. 기술 검증 결과를 남겨 조정 가능.

**검증 대기:** 실제 내부망 PC 사양·한글 버전·실행 허용, Kanana 정확한 배포 리비전·양자화 호환, SQLCipher Windows 빌드, 공식 서식 전부, 법적 기간·위원 구성·표결 경중, 부대별 수신처, 내부 자료 배포 권한. 이를 미확인 상태로 구현하는 방법은 본문에 지정되어 있다.

### 17.2 원문과 변경 사항

- 기존 `징계업무보조_업무프로세스_PRD_v4.0 _1_.md`: 기술·UI 출발점. 업로드·절대 차단·직접 번호 부여·진술 대조·집행 추적 관련 내용은 본 문서로 대체.
- `징계업무보조_개발계획_v1.0.md`, `징계업무보조_설계결정_및_보완계획.md`: 사용자 결정의 이력. 본 문서와 다른 이전 상세 흐름은 최신 의견 반영본을 우선.
- 사용자 채팅의 「261118 징계업무보조 에이전트 기능 기술서 의견v1」: 추가 범위·UI·서식 후보·업무 안내 근거. 원 상세 기술서가 없으므로 그 화면 번호·버튼 A~F를 현재 화면의 존재하는 구성으로 가정하지 않는다.
- 사용자 최종 답변: `종결 시 보관하고, 자료 삭제는 별도 기능으로 분리`.
- 첨부 이미지: 보라색 사이드바·10단계·중앙 챗봇·우측 탭의 시각적 참조. 이미지의 주요비위/시효/관할 녹색 예시 판정을 실제 법적 규칙으로 전사하지 않는다.

세부 의견별 처리는 동봉 `의견반영표.md`, 착수 지시는 `CLAUDE.md`와 `구현순서_및_시작프롬프트.md`, 초기 계약은 `contracts/`, 검토 표는 `review/`에 둔다. 계약 파일은 예시·초기값이며 운영용 공식 법률/서식 패키지가 아니다.
