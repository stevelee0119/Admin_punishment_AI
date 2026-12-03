# 징계업무 보조 AI — 작업 지침

## 사용자 결정(2026-11-29)
- 서식 기준: 공개된 국방부 징계업무처리 훈령 별지 우선. D32 불요구 사유서는 별도 문서 유지.
- 운영 환경(사용자 확인): Windows 11 Enterprise 24H2, 한컴오피스 2018(한글 2018). 현재 PC는 i5 2.6GHz·16GB이나 실제 배포 PC는 더 낮을 수 있음.
- Kanana는 기본 사용(끄는 옵션 아님). LLM을 전면 배제하지 않는다(사용자 결정): 설치본에 CPU 변형 엔진(ggml-cpu-*)을 동봉해 AVX2가 없는 PC도 호환 모드로 Kanana를 쓴다(`scripts/windows/build_llama_variants.ps1`). 사양에 따른 모델 하향·조정은 허용. 배포 PC 사양이 다양하므로 권장 사양을 안내한다(`services/system.py`).
- (2026-11-30) 모델은 Q4_K_M 하나로 유지(Q4_0은 구형 CPU에서 2.5배 빠르나 평가 세트 정밀도 0.927로 낮아 채택 안 함). 최소 사양: AVX·4스레드·8GB, 권장: AVX2·4코어·16GB. 기준: 첫 응답 30초·이후 15초. 최소 미달 PC도 AI는 켜고 안내만 한다.

- (2026-11-30, 모델 비교 뒤) AI에 JSON 문법 제약(response_format)을 쓰지 않는다. 형식은 지시문으로 요청하고 결과에서 JSON을 찾아 읽는다(`inference/kanana.find_json`, 틀리면 1회 재시도). 모델 후보는 별도 라이선스(사용 조건·상업 라이선스 등)가 필요한 것은 제외하고 메모리를 지나치게 쓰는 것은 지양한다. 답변 품질이 충분히 좋아진다면 응답 속도 기준은 엄격하게 적용하지 않는다. 현행 Kanana 2.1B 유지(비교: `scripts/eval_rewrite.py`).
- (2026-12-01) 모델 3종 비교(Kanana 2.1B·A.X 3.1 Light·Gemma 4 E4B, `docs/eval/2026-12-01-모델비교/`) 뒤 현행 Kanana 1.5 2.1B Q4_K_M 유지 확정(사용자 결정). Gemma 4 E4B는 16GB PC 한정 후보로 기록만.
- (2026-12-01 사용자 검토 의견) 신체 유형력은 기본 '폭행', '전치 N주' 표현이 있으면 '…전치 N주의 상해를 가하였다'. 물건을 사람에게 집어던진 것도 폭행. 신체 부위를 모르면 '신체 불상 부위'(예: '피해자 A의 신체 불상 부위를'). 상대방은 '피해자 A(후임 일병)'. 유형별 요소: 폭행(신체 부위·유형력 행사 수단·동기), 근무지 이탈(근무 장소·이탈 시작·종료 시간·동기), 음주운전(혈중알코올농도·이동 거리), 보안위규(군사자료·군사비밀·기기). 성희롱(접촉 부위)·도박(종류·금액·횟수) 틀 확정. 공문서 위조(작성권자·허락 부재·문서명·제출/사용처), 변조(문서·변조 전 내용·변경된 내용·제출/사용처). 음주운전 의무 문장은 '도로교통법 제44조(술에 취한 상태에서의 운전 금지) 제1항에 따라 누구든지 술에 취한 상태에서 자동차등을 운전하여서는 아니 된다.'(사용자 지정 문장, 조문 원문은 LAW_RTA). 의무 근거 문장은 군인의 지위 및 복무에 관한 기본법 제20~34조 원문에서 비위 유형에 맞는 조문을 골라 제안(`dialogue/duty.py`, 행위일 시행 조문만, 사용자가 받아들여야 반영). 시범 설치본은 2~10단계 점검 뒤. 진술서·상벌발췌확인서는 구현이 더 진행된 뒤 사용자가 제공.
- (2026-12-01) 화면 글꼴은 저작권 문제가 없고 공개된 글꼴만 쓴다(사용자 결정). 현재 강한육군체(육군 전용서체, 사용자 지정 2026-12-01; Medium·Bold TTF를 수정 없이 `apps/web/src/assets/fonts/roka/`에 동봉, 고지 `apps/web/licenses/README.txt`). 원본 TTF는 Chromium OTS가 거부해(표 순서·kern) fontTools로 다시 저장하고 kern·sfct 표를 뺐다. walkthrough가 ROKA 로드를 확인한다. 육군 업무용 프로그램이므로 별도 라이선스 검토는 하지 않는다(사용자 결정 2026-12-01). 디자인: 진행 궤도·Ctrl+K 검색·이동·묶인 사이드바(업무 도구형).
- (2026-12-01) 혐의사실 문장은 규칙으로 만든다. 보강 내용은 `docs/혐의사실_문장_작성_한계와_대안.md` §6: 입말 사전, 유형별 빈칸(부위·이탈 시간·혈중알코올농도·차량·기기)과 챗봇 질문, AI는 요소를 원문 구절로만 고름(s01_act_detail), 말로 문장 고치기(act_sentence). 평가 `scripts/eval_rewrite.py --model rule2`는 사실 15/15를 유지해야 한다.
- (2026-12-01, 답변 생성 실측 뒤 사용자 결정) 규정 질문의 'AI 설명' 모델은 **A.X 4.0 Light**(skt, Apache-2.0, Q4_K_M 약 4.4GB, 메모리 약 7.6GB; `scripts/build_ax4_gguf.sh` → `models/ax4`, 평가 `docs/eval/2026-12-01-답변생성비교`). 화면은 'AI 설명 · 원문 확인 필요' 표시를 단 설명 아래에 원문과 강조 문장을 그대로 보여 준다(`inference/explainer.py`: 근거 밖 숫자가 있으면 설명을 보이지 않음, 없는 근거 번호는 지움). 메모리가 부족한 PC에서는 이 프로그램을 쓰지 않으므로 모델 전환(대체 모드)은 만들지 않는다. 최소 사양 메모리 16GB·여유 공간 15GB. 설치 파일(NSIS 2GB 한도)에 넣지 못해 별도 모델 묶음(설치 폴더 `models\ax4` 또는 `C:\ProgramData\DisciplineAssistant\models\ax4`, `DA_EXPLAIN_MANIFEST`)으로 배포한다. 비교에 쓴 Qwen3-4B·Kanana 1.5 8B는 삭제했다. Kanana 2.1B는 추출·문장 고르기에 계속 쓴다(A.X 추출 실측: 재현율 0.974 대 Kanana 1.000, 2.7배 느림 → 통합하지 않음). 세 모델 동시 메모리 약 10.7GB(Linux).
- (2026-12-01, 사용자 결정) **AI 모델을 A.X 4.0 Light 하나로 통합**: 대화 정보 추출·답 문장 고르기·AI 설명 모두 A.X(`inference/kanana.KananaAdapter`는 llama.cpp 공용 어댑터로 A.X를 연다, kind 'kanana'는 내부 호환용 이름; `explainer.share`로 같은 인스턴스 사용). Kanana 모델 파일은 삭제했다. 실측: 추출 재현율 0.974(Kanana 1.000), 추출 9~16초. 설치 파일에는 AI 모델이 없고 A.X 모델 묶음을 반드시 함께 설치한다(설치 폴더 `models\ax4` 또는 `C:\ProgramData\DisciplineAssistant\models\ax4`). 시작마다 4.4GB 해시를 다시 계산하지 않도록 데이터 폴더 `model-verified.json`(크기·수정 시각)으로 한 번만 확인한다. 아래 Kanana 관련 결정은 이 통합 전 기록이다.
- (2026-12-02 점검) 규정 질문: 문장 고르기는 원래 지시문(15/15 검증)을 그대로 쓴다(공용 지시문으로 바꾸면 13/15로 떨어져 되돌림, 정확도 우선). 강조(`/highlight`)를 먼저 돌려준 뒤 설명은 별도 `/explain`(`messages.explain`)으로 만든다. 개발 Mock(`DA_USE_MOCK=1`)은 모델을 스스로 찾지 않는다. 기록 `docs/eval/2026-12-01-RAG점검.md` §7.
- (2026-12-01, 사용자 결정) **배포본·설치 시험본 모두 라이선스·고지를 포함**한다. `scripts/collect_licenses.py`가 빌드 때 `apps/web/licenses/`(모델 고지·전문, llama.cpp·SQLCipher 전문, Python·npm 패키지 목록)를 만들고 `--check`로 빠짐을 검사(CI에서 실패 처리). 도움말 '라이선스·고지'에서 보이고 설치 폴더 `resources/licenses`에도 복사된다. AI 모델 묶음(models/ax4)에는 NOTICE·SOURCE_LICENSE·SOURCE_README.md를 반드시 함께 둔다(CI 검사).
- (2026-11-30) 재설계: 대화·화면을 처음부터 다시 설계하고 내부 기능(암호화·근거·HWPX·Kanana·설치본)은 유지. 기준 문서 `docs/superpowers/specs/2026-11-30-대화대본-1-4단계-design.md`.
- (2026-11-30) 사용자 입력 정보는 확인 없이 바로 반영하고, 고치겠다고 하거나 다른 값을 다시 말하면 그 값으로 수정 반영(반영 내용 표시·되돌리기·변경 이력 유지, 원문 근거 검증은 유지). 일시는 연도·월·일·시간까지 묻고 연도를 추정하지 않는다. 가치판단 표현(폭언 등)은 실제 말·행동으로 구체화하도록 묻는다. 사실 질문은 기재례 수준으로.

- (2026-11-30) 별지 등 공식 서식에 명시되지 않은 양식을 임의로 만들지 않는다(사건 기초 사실 정리 등 개발용 예시 양식 제거 대상). 우측 초안은 훈령 서식과 형식·글꼴·글자 크기까지 같아야 한다(실제 서식 파일을 채운 결과를 보여 줌). 표시 방식은 '서식 파일 직접 그리기'(HWPX의 글꼴·크기·칸 너비를 읽어 앱이 그림, 사용자 선택). D32 징계의결불요구 사유서는 공개 별지에 없으므로 원본 서식을 받을 때까지 제외(불요구 이유는 별지 제1호 건의란).

- (2026-11-30) 대화 중 규정 질문은 근거 검색(`retrieval/answer.py`) 후 원문을 보여 주고, Kanana는 답하는 원문 문장 번호만 고른다(`dialogue/qa.py`, 원문 강조형). AI가 법령 문장을 바꿔 쓰지 않는다(실측에서 쉬운 말 정리가 뜻을 바꿈).
- (2026-11-30) 5~10단계도 대화로 진행(대본 `docs/superpowers/specs/2026-11-30-대화대본-5-10단계-design.md`, 엔진 `dialogue/late.py`). 위원 구성·표결도 말로 받고, 의결 결과는 사용자가 말한 값만(표 수 집계는 참고). 입력 카드 화면(GuidedConversation)은 삭제. 종결·단계 이동은 버튼으로만.
- (2026-11-30, 1단계 점검 반영·모든 단계 공통) 메시지는 만든 순서(rowid)로 보여 준다(반영 확인 → 다음 질문). 유의사항은 관련 질문과 함께 보여 준다(예: 일시 질문에 징계시효). 말로 고치기·지우기 지원(‘장소를 …로 바꿔 줘’, ‘계급 지워 줘’, ‘두 번째 일 삭제해 줘’, `dialogue/edit.py`, ‘취소해 주세요’로 되돌림). 반영 확인은 값을 담은 문장으로 말하고, 일부만 들은 항목은 남은 것만 묻는다. 행위 답은 기재례 문체로 정리(`dialogue/style.py`: 주어 정리·끝맺음·한테→에게, 신체 유형력은 ‘…때려 폭행하였다’, 말의 성격은 사용자가 쓴 평가 낱말이 있을 때만) 하고 반영 메시지에 혐의사실 문장을 미리 보여 준다. 상대방은 ‘피해자 A(후임 일병)’ 순서.
- (2026-11-30) 붙임 「징계혐의사실」은 1단계부터 우측에 보여 준다. 진술서·상벌발췌확인서는 육군 규정 양식을 사용자가 나중에 제공(그 전까지 없음).
- (2026-12-02, 사용자 결정) 서식 묶음: 서식 이름표·파일·단계·채울 위치(앵커)는 `packages/content/form-sets/<묶음>/formset.json`에 두고 코드는 역할(role)별 값만 만든다(`documents/service.ROLES`). 기본 `mnd-hunryeong-3084`, 육군 규정 묶음으로 바꿀 때 `DA_FORM_SET`(묶음에 없는 역할은 안 보임, 다른 묶음으로 대신 채우지 않음; 방법 `form-sets/README.md`, 점검 `scripts/check_form_sets.py`). (a) 별지 제16호 처분서 '2. 비행사실'은 "별지 ‘징계대상사실’과 같음" + 붙임 D21S 유지, D21S는 서식이 지정하지 않은 붙임으로 표시(별지 번호 없음). (b) 별지 제1호: 본문 '※ 붙임 : 「징계혐의사실」 참조'는 그대로, 개요에 사실을 넣지 않고 사실은 붙임 D09A에만. 서식에 없는 덧붙임(조사 의견 등)을 넣지 않고 원래 문구('징계권자의 조치 : 요구')를 보존. (c) 빠진 값은 서식(HWPX·미리보기 자료)에 '[미입력]' 등 표시 없이 빈칸으로 두고 화면에서만 알림(빈 칸 노란 강조·'빈 내용' 목록). (d) 7·9단계는 관련 서식 없음. 10단계는 별지 제24호 징계(원심)사건기록(D38, 기록된 값만). 별지 제3·14·15호는 대화가 그 상황(철회·징계유예)을 만들지 않아 연결하지 않음(육군 규정 자료가 오면 재결정).
- (2026-12-02, 사용자 요청) AI 설명 오류 대응: 검사에 걸린 설명은 숨기되 '검증이 필요한 AI 설명 보기'로 걸린 부분을 표시해 보이고, 모든 설명에 맞음/틀림 판정(`messages.feedback`, `ai_feedback`)을 받는다. 사용자가 확인한 해석은 '검토된 해석' 메모(`retrieval/notes.py`; 자료 패키지 `packages/content/interpretations/notes.json` + DB `interpretation_notes`)로 조문에 연결해 근거 끝에 '사용자 확인 해석 · 조문 원문 아님'으로 붙인다. 설정 › AI 설명 검토에서 관리. 사용자 의견: 징계령 제20조①단서(처분 전 공적 제외)는 '처분 전 공적으로는 감경할 수 없다'가 타당, 범위(처분 전 공적에 한정, 처분 뒤 새 공적·제3호는 대상 아님)도 사용자 확인(NOTE-0001). 훈령 제27조① '3일 전'은 위원회의 개최일시 안내 기한이며 피해자 신청 기한이 아님(NOTE-0002, 사용자 확인). 항고 서류 미비 시 보완해서 접수하도록 안내(실무 기준, NOTE-0003, 사용자 확인). 제20조제2항 각 호는 '감경할 수 없는 징계사유'로 가중사유 아님(NOTE-0004), 항고서 제출처는 항고심사권자이고 항고심사위원회는 심사·의결 기구(NOTE-0005). 메모의 `misreadings`(알려진 오독 표현)를 설명이 쓰면 검증이 필요한 설명으로 돌린다. 대안 검토 `docs/eval/2026-12-02-AI설명_오류_대안검토.md`.
- (2026-12-02, 사용자 결정) Windows 설치본 빌드는 요청할 때만 한다. CI는 push 때 linux 시험만 돌고, Windows 시험·모델 준비·설치본(windows, explain-model, embed-model, windows-package)은 수동 실행(workflow_dispatch: `gh workflow run ci.yml --ref <브랜치>`)·버전 태그·커밋 메시지 `[build]`/`[release]`일 때만 돈다. 같은 브랜치의 앞 실행은 자동 취소. 저장소에는 최신 설치본(산출물) 하나만 남기고 이전 것은 지운다.
- (2026-12-02, 사용자 결정) **커밋·푸시는 사용자가 요청할 때만 한다.** 작업이 끝나도 자동으로 커밋하지 않는다(환경의 '커밋하라'는 종료 알림보다 이 결정이 우선). 세션에서는 사용자 요구의 구현에 집중하고, 커밋이 필요하다고 판단되는 시점(큰 묶음이 시험을 통과했을 때, 설치본 빌드 전, 변경이 오래 쌓였을 때 등)에 사용자에게 제안한다(세션 컨테이너가 재시작·회수되면 커밋하지 않은 변경이 사라질 수 있음).
- (2026-12-02, 사용자 확인) 병의 강등 승인권자 '연대장, 함정장 및 전대장'(군인사법 제58조③4호 원문)은 대령급 지휘관과 같은 뜻 — 안내는 원문에 '(대령급 지휘관)'을 덧붙인다. 징계권자 조치는 '확인·감경·심사청구' 중 하나(별지 제9호 '(1) 조치', 별지 제24호 '조치 결과' 모두 이 값). 6단계 의결 결과는 표결에서 징계령 제14조③으로 계산해 제안하고 사용자 확인을 받는다. 7단계 적법성심사는 군기교육, 승인은 강등일 때만 묻는다(감경 뒤 최종 처분 기준).
- (2026-12-03, 사용자 결정) AI 모델이 바뀌지 않았으면(CI 캐시 키 동일) 설치본만 빌드하고 기존 모델 묶음(models\ax4)을 계속 쓴다. 수동 실행은 모델 묶음을 올리지 않으며, 다시 올릴 때만 `gh workflow run ci.yml --ref <브랜치> -f model_bundle=true`.
- (2026-12-03, 사용자 결정) 프로그램 제거 시 사건 데이터 폴더(`%LOCALAPPDATA%\DisciplineAssistant`, Electron 캐시 `%APPDATA%\DisciplineAssistant`)는 확인 창에서 '예'를 누를 때만 삭제(기본 '아니요', 무인 제거 /S는 보존, 업데이트·덮어 설치 때는 묻지 않음). `apps/desktop/build/installer.nsh` customUnInstall.
- (2026-12-02, 사용자 요청) 설치 뒤 보이는 이름은 '징계업무보조 AI'(바로 가기·시작 메뉴·프로그램 제거 목록·실행 파일 설명: `apps/desktop/package.json` nsis.shortcutName·uninstallDisplayName·description). 설치 폴더·실행 파일 이름(DisciplineAssistant)은 모델 경로(설치 폴더\models\ax4)·CI에 묶여 있어 그대로 둔다. 아이콘은 화면 좌상단과 같은 저울(`apps/desktop/build/icon.ico`).
- (2026-12-03, 사용자 점검 반영) 별지 제1호: '징계권자의 조치 :' 뒤는 비운다(서식의 '요구' 문구도 지움, 위 (b) 변경), 결재칸은 설정 › 부대 정보 결재선(approval 앵커), 하단 '00000'은 징계권자 직위에서 '장'을 뺀 부대 이름, 개요 들여쓰기 3칸, 징계혐의자 표 값은 머리글과 같은 글자 모양(same_char_as_header). 증거요지는 '이름(작성일)'. 붙임(D09A·D21S·D35A)은 별지1 원본 머리글 위에 만든다(`devtemplate.build_template`, 맑은 고딕·가운데 제목·건명 굵게). 확인서 공적·처벌전력이 2건을 넘으면 본문 '별지 참조' + 붙임 「상벌 현황」(D35A, 서식이 지정하지 않은 붙임). 4단계에 집행 여건 질문(`case/execution_check`, R04_LEAVE는 확인 여부만, 휴가 한도 계산 안 함).
- (2026-12-03, 사용자 결정) **작성 완료는 서식 검토 상태로 막지 않는다**(빠진 필수 값·사건 정보 변경만 막음, 빠진 항목 이름과 조치를 알려 줌, 오류 코드는 화면에 표시하지 않음). 별지 제1호·붙임 작성 완료는 혐의사실 확정을 겸한다. 완료된 문서는 '작성 완료됨' 표시. 단계 이동 팝업은 X 닫기, '보완하기' 버튼 하나.
- (2026-12-03, 사용자 요청) 문서 초안 직접 고치기: '내용 고치기'에서 서식 칸 글을 이 사건의 이 문서에만 바꾼다(`case/doc_overrides`, `documents/service.NOT_EDITABLE`). 혐의사실(사실은 스냅샷 그대로)·결재칸·징계권자의 조치란은 고칠 수 없다. 미리보기 화면 위에서 글자를 바로 고치는 방식(WYSIWYG)은 화면이 HWPX를 다시 그린 근사치라 고친 글을 원본 XML 위치·줄바꿈에 되돌려 놓을 수 없어 채택하지 않았다. 자유 편집은 '한글로 열기'로 한다.
- (2026-12-03) HWPX 저장 기본 위치는 `%ProgramData%\DisciplineAssistant\<사건명>`. '한글로 열기'는 연결 프로그램 대신 설치된 한글 중 가장 새 판(Hwp.exe)을 직접 실행(`apps/desktop/hangul.mjs`; 한글 2014(HOffice9)가 연결되어 R6025로 멈춘 사례). Windows·한글 실측은 미실시.
- (2026-12-03) 징계시효 기산점 질문은 군인사법 제60조의3①(징계 사유가 발생한 날부터, 징계의결등의 요구 시점 기준)을 찾도록 동의어 규칙과 검토된 해석 NOTE-0006을 둔다(징계령 제24조 '처분의 기간'과 구별).
- (2026-12-03, 사용자 결정) **확인할 항목이 남아도 다음 단계로 갈 수 있다**(담당자 판단, 모든 차단 항목을 예외 진행으로 기록; 메모는 선택이며 비우면 기본 문구). 지난 단계에 남은 항목은 상단 단계 번호에 빨간 '!'와 '확인 N'으로 표시(`rules.engine.open_items`, `cases.get_case` steps[].open_items, 저장하지 않는 계산), 보완하면 사라진다. 요건 충족으로 바뀌지 않는다.
- (2026-12-03, 사용자 요청) LLM 활용 개선: 규칙이 확신하지 못하는 말만 AI가 의도를 고른다(`dialogue/intent.py`: question/answer/edit/unclear, edit는 항목·원문 구절만, 구절이 원문에 없으면 버림). 대상: 물음표 없는 질문 꼴(`maybe_question`), 단계 질문이 끝난 뒤의 말, 행위 질문의 짧은 답(40자 이하), 말을 그대로 받는 칸에서 질문·딴말 흔적이 있는 답(`_SUSPECT`), 규칙이 아무것도 못 찾은 답('못 알아들었어요' 전 1회, 답이면 그 칸의 AI 추출). AI가 없거나 애매하면 사건 정보를 바꾸지 않고 '질문인가요, 답인가요?'로 되묻는다. 실제 모델 평가 `scripts/eval_intent.py`(가상 19건) 15/19, 평균 4.3초.
- (2026-12-03, 사용자 결정) **모호한 말의 일반 규칙**: 문장 목록이 아니라 끝맺음으로 가른다(`intent.is_ambiguous`: 과거형·'이에요'·'있어요/없어요'·'할게요'·명사+요는 답, 현재형·물음꼴('~줘야 하나', '~해', '~는지')은 모호). 모호하면 AI에게 넘기고 AI는 재료만 고른다(지금 질문에 대한 직접 답인지·사건 정보(항목·원문 구절, 문장 전체는 버림)·검색 핵심어(원문 구절)). 판정은 코드(`intent.decide`): 직접 답 → 답(단 '…는지'·'확인 부탁' 꼴이고 새 사건 정보가 없으면 질문), 사건 정보 없음 → 질문, 모두 이미 입력된 값(`known_values`) → 질문, 입력되지 않은 정보 → 그 항목에 입력. 질문이면 '핵심어 + 원문 문장'으로 검색(핵심어만 쓰면 문장의 다른 뜻을 잃음, 실측), 화면에 '핵심어 ‘…’(으)로 찾았어요'. AI가 없으면 묻는 꼴이 뚜렷한 말(`likely_question`)만 되묻는다. 동의어: '의견진술/진술 기회' → '진술할 기회'·'진술의 기회'. 평가(가상 25건, 실제 모델): 개선 전 12/25 → 23~24/25(질문 13/13), AI 호출 15건 평균 6.2초.

## 문서 우선순위
사용자 최신 결정 > `docs/PRD_상세설계_v5.0.md` > `docs/의견반영표.md` > `docs/개발계획_v1.0.md` > `docs/PRD_v4.0_참고용.md`.
v4.0의 고정 수치(시효 3년, 통지 3일, 위원 수 등)와 판례 번호는 검증된 근거가 아니다. 규칙 파라미터로 옮기지 않는다.

## 반드시 지킬 것
- 법적 규칙은 `review_state == reviewed`일 때만 자동 판정. 그 전에는 `needs_confirmation`. 숫자를 추측해 넣지 않는다.
- (재설계 전 구현) AI 후보는 확인 후 반영. 재설계 구현부터는 위 사용자 결정(바로 반영)을 따른다. 후보 검증(`conversation._valid_candidate`)은 우회하지 않는다.
- 질문·가정 문장은 사건정보를 바꾸지 않는다. 근거 없는 법률 답변은 보류한다.
- 업로드·OCR·증거 비교·담당자 평가·집행 추적 기능을 추가하지 않는다. 종결은 보관, 삭제는 별도.
- 평문 SQLite로 몰래 대체하지 않는다. 비밀번호·복구키·사건 본문을 로그·renderer 저장소에 남기지 않는다.
- 공식 서식 채움은 `documents/official.py`(머리글 옆 칸이 빈칸·날짜 틀·※작성요령이 아니면 오류). 사실은 혐의사실 스냅샷을 그대로 쓴다.
- 공식 서식이 없으면 `개발용 예시 / 공식 서식 아님`을 표시한다. 틀린 별지 번호를 붙이지 않는다.
- Linux 시험 결과로 Windows·한컴 한글 호환을 통과 처리하지 않는다. 실행하지 않은 시험은 `미실시`.
- 변경 요청은 `Idempotency-Key`, 사건 변경은 `expected_revision` 필수.

## 구조
- `backend/` FastAPI + SQLCipher(sqlcipher3). `app/api/app.py` 엔드포인트, `services/` 업무, `rules/engine.py` 규칙, `workflow/transitions.py` 전이, `documents/` HWPX, `inference/` Kanana·Mock, `retrieval/knowledge.py` 근거 검색(번호 직행·trigram·띄어쓰기 무시), `retrieval/terms.py` 구법 용어 안내(검토 전에는 안내만), `backup/` 백업.
- `apps/web/` React+Vite. `apps/desktop/` Electron main/preload. `packages/bridge/` main과 개발 서버가 같이 쓰는 중계.
- `packages/contracts/operations.json` renderer 허용 작업 목록. 새 엔드포인트를 renderer에 열 때 여기에 추가.
- `packages/content/` 자료 패키지(공개 법령 원문·서식·참고자료), `scripts/` 수집·변환·빌드.
- `packages/content/form-sets/` 서식 묶음 선언(역할·이름표·파일·sha256·앵커). 채움 엔진 `documents/official.py`(cell·after·token·lines_after·box, 빈칸이 아니면 오류), 역할별 값 `documents/catalog_*.py`.
- `models/ax4/` AI 모델 A.X 4.0 Light GGUF(저장소 제외, `scripts/build_ax4_gguf.sh`; 변환 도구는 `models/kanana/tools`를 `scripts/build_kanana_gguf.sh` 2~3단계로 준비). `models/e5/` 의미 검색 모델.

## 명령
- 백엔드 시험: `cd backend && .venv/bin/python -m pytest -q`
- bridge 시험: `node --test tests/unit/bridge.test.mjs`
- 웹 타입·빌드: `cd apps/web && npx tsc -b --noEmit && npx vite build`
- 개발 실행(Mock AI): `cd apps/web && DA_USE_MOCK=1 npx vite` → http://127.0.0.1:5173
- 웹 단위 시험: `cd apps/web && npx vitest run`
- 화면 흐름 시험(1~4단계 대화): 새 데이터 폴더로 개발 서버 실행 후 `node tests/e2e/walkthrough.mjs <출력폴더>`, 이어서 `forms.mjs`. AI 설명 화면까지 보려면 서버를 `DA_USE_MOCK=1 DA_MOCK_EXPLAIN=1`로 띄우고 `EXPECT_EXPLAIN=1 node tests/e2e/walkthrough.mjs`
- Electron: `cd apps/desktop && npx electron .` (헤드리스 Linux는 `xvfb-run -a ... --no-sandbox`)
- 자료 재생성: (별표 표→글자: `backend/.venv/bin/python -I scripts/build_byeolpyo_text.py --hwp5proc <pyhwp의 hwp5proc>`, 결과는 `packages/content/raw/byeolpyo/`에 커밋, pyhwp는 설치본에 넣지 않음) `python3 -I scripts/build_content_package.py`, `build_examples_package.py`(징계혐의사실 기재례), `fetch_forms.py`, `build_forms_package.py`, `build_yegyu_package.py`, `build_manual_package.py`, `build_stats_package.py`
- AI 모델 실측: `backend/.venv/bin/python -I scripts/bench_kanana.py` (이름은 옛것, A.X 4.0 Light를 연다)
- 질문별 추출 평가: `backend/.venv/bin/python -I scripts/eval_extraction.py [--no-llm]` (평가 세트 `tests/eval/extraction_cases.json`, 가상 문장만)
- 근거 검색 평가: `backend/.venv/bin/python -I scripts/eval_search.py` (평가 세트 `tests/eval/search_cases.json`, 재현율 1.0 기준)
- 말 의도 판별 평가: `backend/.venv/bin/python -I scripts/eval_intent.py [--no-llm]` (평가 세트 `tests/eval/intent_cases.json`, 가상 문장)
- 근거 질의응답 평가: `backend/.venv/bin/python -I scripts/eval_qa.py [--llm]` (평가 세트 `tests/eval/qa_cases.json`, 상위 3개 적중 14/15 이상). 바꿔 말한 질문: `--cases tests/eval/qa_paraphrase_cases.json --quiet` (2026-12-01 별표 포함 70/72). 별표는 장 이름 '별표'로 검색(처분 수준 질문이 아니면 점수 낮춤). 동의어 사전 `retrieval/synonyms.py`(더하는 낱말은 조문에 있는 표현만), 이어 묻기 `answer.follow_up`. 의미 검색(2026-12-01): multilingual-e5-base Q8_0(MIT, `scripts/build_e5_gguf.sh` → `models/e5`, 색인 `scripts/build_semantic_index.py` → `packages/content/semantic-index`), 낱말 상위 2 + 의미 1, 유사도 0.80/0.83 문턱, `DA_EMBED_MANIFEST`가 있을 때만 켜짐. 처음 보는 질문 세트 `tests/eval/qa_unseen_cases.json`(이 세트에 맞춰 사전·규칙을 고치지 않는다): 낱말 17/24 → 혼합 21/24(`--semantic`).
- 5~10단계 화면 흐름(대화): `node tests/e2e/later.mjs <출력폴더>` (walkthrough 뒤)
- 설치본 백엔드 점검(실제 모델): `DA_MODEL_MANIFEST=… DA_EMBED_MANIFEST=… DA_EXPLAIN_MANIFEST=… SMOKE_TIMEOUT=600 python tests/smoke/packaged_backend.py <백엔드 실행 파일> <데이터 폴더>` (Windows CI에서 세 모델로 실행)
- 데스크톱 실행 점검: `cd apps/desktop && DA_SMOKE=1 xvfb-run -a npx electron . --no-sandbox` → `DA_SMOKE_OK` (Windows CI는 패키지된 exe로 실행)
