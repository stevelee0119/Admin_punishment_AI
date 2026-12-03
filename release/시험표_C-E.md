# C·E 시험표 (2026-11-29, 개발 컨테이너 Linux x86_64 · 4 vCPU Xeon 2.3GHz · 16GB)

실제로 실행하지 않은 항목은 `미실시`다. Linux 결과로 Windows·한컴 한글 호환을 통과 처리하지 않는다. 사례는 모두 가상이다.

## 실행한 시험
| 범위 | 명령 | 결과 |
|---|---|---|
| 백엔드 전체(인증·암호화·revision·후보·전이·예외·문서·HWPX·백업·근거·B2·C·E·추출) | `cd backend && .venv/bin/python -m pytest -q` | 64 통과 |
| C: 5단계 미충족→사유 없는 예외 거절→입력 후 충족, 일시 형식 검증 | `tests/test_c.py` | 통과 |
| C: 공식 서식(훈령 별지6·6의2·9·16·16의2·17) 원본 채움, 고정 문구 보존, 확정 사실 스냅샷 재사용, 미확인 부가금 미기재, 공식 서식 완료 차단 | `tests/test_c.py` | 통과 |
| C: 표결 집계(징계령 제14조③ 방식, 참고 집계), 계산만으로 의결값 불변, 입력 변경 시 채택 거절(최신성), 채택 후 반영 | `tests/test_c.py` | 통과 |
| C: 최종 조치 없이 예외 진행 불가, 승인 회신 미입력 차단(예외 가능), 수신처 미검증 시 '확인 필요', 사용자 확정 | `tests/test_c.py` | 통과 |
| C: 교부불능 기록만으로 도달로 보지 않음, 10단계 종결(보관) | `tests/test_c.py` | 통과 |
| C: 중지·재개·이송(사유·일자 필수, 중지 중 단계 이동 불가·입력 가능), 상태 이력 | `tests/test_c.py` | 통과 |
| E: 사건 삭제(미리보기·확인 문구·다른 사건 유지·blob 정리 journal) | `tests/test_e.py` | 통과 |
| E: 하루 첫 잠금 해제 자동 백업, 최근 7개 순환(수동 백업 유지), 내보내기 해시 확인·덮어쓰기 금지 | `tests/test_e.py` | 통과 |
| E: 다른 설치에 복원(당시 비밀번호 필요, 안전 백업, journal, 이전 vault 보관), 중단된 복원 시작 시 되돌림 | `tests/test_e.py` | 통과 |
| E: Ed25519 서명 업데이트(신뢰 키 없음·서명 변조·다른 키·경로 탈출·하위 버전 거절, 적용 전 안전 백업) | `tests/test_e.py` | 통과 |
| 화면 흐름 1단계(walkthrough), 2~4단계(b2), 5~10단계(later: 채팅 답→확인 카드, 입력 카드, 위원·표결 집계·채택, 중지·재개, 문서 초안, 종결, 설정 PC 점검·삭제 범위) | `node tests/e2e/*.mjs` (Mock AI) | 3개 모두 통과, 콘솔 오류 0 |
| Windows 러너 CI(GitHub Actions, Windows Server 2025, Python 3.11) | `.github/workflows/ci.yml` | 백엔드 65 통과·bridge 4 통과·웹 빌드 통과(run 46309897027). 이 과정에서 Windows 전용 결함 2건 발견·수정: ① `sqlcipher3-binary`에 Windows 배포본이 없어 설치 불가 → `sqlcipher3` 0.6.5 ② Windows에 시간대 DB가 없어 `Asia/Seoul` 실패 → `tzdata` 추가·설치본 포함 |
| Windows 설치본 빌드·설치본 백엔드 실행(CI `windows-package`, Windows Server 2025, 2코어·8GB) | PyInstaller → `tests/smoke/packaged_backend.py` → electron-builder NSIS | 통과(run 46311161909): DA_READY 1.3초, 운영 프로필 최초 설정, 번들 자료 9종, 별지1 원본 저장, PC 점검, 자동 백업, SQLCipher 4.20. 설치 파일 `DisciplineAssistant Setup 0.1.0.exe`(산출물 117MB, 14일 보관, **모델 미포함**·코드 서명 없음) |
| **Windows 설치본 + Kanana**(CI run 46311946524, Windows Server 2025 · 2코어 · 8GB · AVX2) | model 작업(공식 리비전 변환·캐시) → windows-package | 통과: 설치본 백엔드 DA_READY 2.8초(모델 로딩 포함), Kanana 사용 상태, 채팅 문장 추출 동작(첫 응답 11.0초). 모델 포함 설치 파일 산출물 1,605MB(14일 보관) |
| Kanana 응답 시간 개선(Windows CI, 2코어·8GB, 설치본 백엔드) | `tests/smoke/packaged_backend.py` | 시작 직후 첫 질문: pilot.16 24.4초 → pilot.18 42.2초(예열 대기 결함) → **pilot.19 13.0초**. 이후 질문: 5.6·9.2·11.0초 → **3.4·5.0·6.0초**. 원인은 질문별 지시문 첫 처리. 지시문 캐시(512MB)·1단계 예열·사용자 요청 우선으로 개선. OpenMP는 원인이 아님(24.4 vs 24.5초) |
| 시범 설치본 배포 | GitHub Release | v0.1.0-pilot.26(모델 Q4_K_M, CPU 변형 엔진 동봉, 1.6GB, SHA-256 657A6766…605F) |
| CPU 수준별 실측(Windows Server 2025, **2코어**·8GB, 설치본 백엔드, 대상자 질문) | `tests/smoke/packaged_backend.py` | 자동 선택(AVX2 이상): 시작 직후 14.4초, 이후 4.5·6.8·8.2초 / **AVX 엔진만**(최소 사양 CPU 모의): 시작 직후 50.1초, 이후 9.6·13.7·16.1초 / 기본 엔진만(최소 미달): Kanana 로딩 확인. 2코어는 최소 사양(4스레드)보다 낮아 비관적 수치이며, 시작 직후 값에는 예열 대기가 포함됨. 4스레드 AVX PC 실측은 미실시 |
| 변환 재현성 | CI 변환 결과와 로컬 변환 결과 비교 | 크기 동일(1,522,796,896바이트), sha256 다름(로컬 c06a9c02…, CI 76bc2f0d…). 각 설치본은 자기 manifest의 해시로 무결성을 확인하므로 동작에는 문제없음. 바이트 단위 재현 변환은 확인 필요 |
| 설치본 백엔드 + Kanana(Linux) | 같은 점검 + 모델 지정 | 통과: DA_READY 2.6초, Kanana 추출 동작(첫 응답 10.3초, 로딩 포함) |
| 설치본 결함 수정 | — | 설치본을 실제로 만들어 발견: 운영 프로필 초기 자료 미설치, 자원 경로, pkg_resources 시작 실패, 진입점 상대 import, numpy·llama_cpp 모듈 누락 → 모두 수정 |
| Electron(Xvfb) 실행·백엔드 연결 | Playwright `_electron` | 최초 설정 화면 표시. Chromium 구성요소 업데이트 외부 연결을 발견해 차단 스위치 추가 후 재실행에서 외부 연결 없음 |
| 질문별 추출(규칙+Kanana), 1~10단계 가상 53문장·기대값 107 | `scripts/eval_extraction.py` | 규칙만 재현율 0.701·정밀도 0.974 → 규칙+Kanana **1.000·0.982**, 틀린 값 0, 금지 위반 0, 응답 중앙값 6.2초·p95 14.7초 (`release/kanana-extraction-eval-dev.json`). 기대 밖 값 2건(문맥상 개연성 있는 추정: 수사 종료 통보→통보 구분 '수사기관', 군인권지키미 요청→적법성심사 '적용'). 개선 규칙을 같은 세트의 오류에서 만들었으므로 낙관적이며 실제 업무 문장으로 재측정 필요 |
| Electron 45.5.0 실행 점검(창·preload·CSP·백엔드 연결, 2026-11-30, Linux xvfb) | `DA_SMOKE=1 xvfb-run -a npx electron . --no-sandbox` | 통과: `DA_SMOKE_OK` Electron 45.5.0 · Chromium 156.0.8078.109 · Node 24.22.3. 상향 직후 `protocol.handle` 안 `net.fetch(file://)`가 자체 외부 차단 규칙에 걸려 화면이 뜨지 않던 회귀를 찾아 파일 직접 읽기로 고침. 첫 실행 1회에서 Chromium의 외부 접속 시도(redirector.gvt1.com, 프록시 거절) 관찰 — 새 프로필 재실행 3회는 재현 안 됨, Windows에서 확인 필요 |
| 1~4단계 대화 화면 흐름(2026-11-30, Linux 개발 서버·Mock AI·Chromium) | `node tests/e2e/walkthrough.mjs` | 통과: 최초 설정 작성자 정보 → 대본 1~4단계 대화 → 되돌리기·다시 묻기 → 되돌리기 거절(UNDO_HAS_LATER) 안내 → 버전 충돌 뒤 문장 유지·다시 보내기 → Enter 두 번에도 1회 전송 → 확인서 작성자 표시·고치기. 화면 오류 0 |
| 서식 그리기·1단계 중지 서식(대화로 값 고치기) | `node tests/e2e/forms.mjs` | 통과(오류 0) |
| 5~10단계 대화 화면(계획 6, Linux 개발 서버·Mock AI) | `node tests/e2e/later.mjs` | 통과(오류 0): 대본 문장으로 5~10단계 진행 — 연도 되묻기, 위원 구성·표결·참고 집계, 출석통지서·의결서·처분서 문구, 7단계 '공식 서식 없음' 안내, 종결(보관) 버튼, 설정 화면 점검 |
| 근거 검색 평가(조문 701개, 질문 23개) | `scripts/eval_search.py` | 재현율 1.0(2041/2041), 번호 직행 5/5, 구법 용어 안내 2/2 |
| 근거 질의응답(RAG·원문 강조형, 가상 질문 15개, 이 개발 컨테이너 4 vCPU·실제 Kanana Q4_K_M) | `scripts/eval_qa.py --llm` | 근거 검색 상위 3개 적중 15/15, AI가 고른 문장에 핵심 표현 포함 14/15, 평균 15.9초·최대 25.2초. 처음 시도한 '쉬운 말 정리'는 검사 통과 13/15였으나 원문 대조 결과 4건이 뜻이 바뀌거나 요건 누락 → 원문을 바꾸지 않는 방식으로 변경(사용자 결정). 결과: `tests/eval/qa_llm_result_2026-11-30.jsonl` |
| 대화 중 규정 질문·정리 보기 화면 | `node tests/e2e/walkthrough.mjs` | 통과: 근거 원문 표시·강조(Mock), 질문 흐름 유지, 정리표 |
| 5~10단계 대화 엔진(대본 장면·서식 문구·검토 반영 말투 변형) | `tests/test_dialogue_s5_10.py`, `tests/test_final_review_6.py` | 27건 통과(백엔드 전체 246건) |
| Electron 45 설치본 Windows 실행 점검(패키지된 exe, `DA_SMOKE`, Windows Server CI) | CI `windows-package` run 46512094519 | 통과: 창·preload·CSP·백엔드 연결(`DA_SMOKE_OK`). 실제 Windows 11 PC는 미실시 |
## 미실시
| 항목 | 이유 |
|---|---|
| Windows 11 클라이언트에서 설치 파일 실행(설치 마법사·바탕화면 실행)·인터넷 차단 환경·한컴 한글에서 별지6·6의2·9·16·16의2·17 채움 결과 열기·인쇄 | Windows·한글 없음 |
| 운영 PC에서 Kanana 응답 시간·메모리 실측(권장 사양 확정) | 운영 PC 없음. 권장 사양은 개발 실측 기반 잠정값 |
| 실제 업무 문장 기준 추출 평가 | 가상 문장으로 측정함. 실제 업무 문장 예시 확보 후 별도 세트로 재측정 |
| 법무 검토(통지 기간·정족수·경중 순서·적법성심사 적용·집행 계산) | 검토 결과 없음 → 모두 '확인 필요' |
| 배포 서명 키 | 발급 도구(`scripts/update_keys.py`·`sign_update.py`) 완성·종단 시험 통과. 실제 배포 키는 발행 담당자가 발급(미발급) |
| 실제 전원 차단 중 복원 | journal 상태별 되돌림만 시험 |

## 서식 직접 그리기 (재설계 계획 1, 2026-11-30)
| 항목 | 환경 | 결과 |
|---|---|---|
| 별지 제1·2·4·5·5의2호 원본 PDF와 앱 그림 나란히 비교(`scripts/compare_form_render.mjs`) | Linux 개발 서버, 돋움·굴림·한양견고딕 없음(대체 글꼴) | 표 개수·칸 배치·병합·행 순서 원본과 같음. 글자 폭은 대체 글꼴이라 다름(돋움 대신 Noto Sans KR). |
| 같은 비교 — Windows 11 + 한글 2018 글꼴 | 사용자 PC | **미실시** |
| 우측 서식 표시 화면 흐름(`tests/e2e/forms.mjs`): 쪽이 패널 안에 들어감, 표 4개 이상, 칸 밖 넘침 없음, 긴 혐의사실 표시, 확인서 작성자(최초 등록 정보) | Linux, Chromium | 통과 |
| 한글 2018에서 새 서식(별지 제2·4·5호, 붙임) 열기·칸 밀림 | 사용자 PC | **미실시** |
| Electron 45 실제 PC: HWPX 저장 위치·백업 파일 대화상자(43부터 기본 위치 다운로드 폴더), 한글로 열기, 잠금(화면 잠금·절전) | 사용자 PC | **미실시** |
| Electron 45 오프라인 PC에서 외부 접속 시도 없음(방화벽 로그) | 사용자 PC | **미실시** |
| 1~4단계 대화 화면 Windows 11·Electron 실제 PC(한글 입력기 조합 중 Enter 포함) | 사용자 PC | **미실시** |
| 근거 질의응답 문장 강조 시간 — Windows 최소 사양 PC(AVX·4스레드) | 사용자 PC | **미실시** |
