# A·B1 시험표 (2026-11-29, 개발 컨테이너 Linux x86_64 · 4코어 · 15GB)

실제로 실행하지 않은 항목은 `미실시`다. Linux 결과로 Windows·한컴 한글 호환을 통과 처리하지 않는다.

## 실행한 시험
| 범위 | 명령 | 결과 |
|---|---|---|
| 백엔드 단위·통합(인증·암호화·revision·idempotency·후보·전이·예외·문서·HWPX·백업·근거 검색) | `cd backend && .venv/bin/python -m pytest -q` | 32 통과 |
| bridge 허용 목록·세션 비노출 | `node --test tests/unit/bridge.test.mjs` | 4 통과 |
| 웹 타입검사·운영 빌드 | `npx tsc -b --noEmit && npx vite build` | 통과 |
| 화면 흐름(Playwright, Mock AI): 최초 설정→시작 안내→새 사건→채팅 후보 확인→직접 입력→초안 생성→질문 보류·근거→예외 사유 공백 거절→예외 진행→좁은 화면 서랍→법령 검색→사건 목록 | `node tests/e2e/walkthrough.mjs release/screenshots` | 통과, 콘솔 오류 0 (화면 11장) |
| Electron(Xvfb): app:// 번들, 백엔드 자식 프로세스, IPC, CSP | CDP 점검 | `window.da`는 invoke만, Node 접근 없음, 외부·loopback fetch 차단, 미허용 작업 거절, 세션 renderer 비노출, 실제 Kanana 로딩 |
| 공개 서식 HWPX 47종 안전 파싱·재직렬화 | 스크립트 | 47/47 통과 |
| Kanana Q4_K_M 실측(가상 6문장) | `scripts/bench_kanana.py` → `release/kanana-bench-dev.json` | 로딩 약 2.1초, 응답 중앙값 약 11.9초, p95 약 19.9초, 최대 RSS 약 2.6GB, 형식 오류 0 |

## Kanana 품질 관찰(개발 실측, 6문장)
- 원문 위치를 모델이 직접 계산하면 검증 통과 0건 → 서버가 인용문 위치를 계산하도록 변경.
- 값·인용 불일치(예: 이름 '본인'), 질문 문장의 후보, 날짜 없는 일자 모드 후보를 서버 검증이 거절.
- 재현율이 낮다: 첫 문장에서 날짜·장소 미추출, '10일이 아니라 12일' 정정 미추출. D 마일스톤의 50개 이상 평가 세트로 측정·개선 필요.

## 미실시
| 항목 | 이유 |
|---|---|
| Windows 11 오프라인 설치·실행(AT-01) | Windows 환경 없음. `scripts/windows/build.ps1`, PyInstaller spec, electron-builder 설정만 준비 |
| 한컴 한글에서 생성 HWPX 열기·편집·인쇄 | 한글 미설치. 개발용 예시 HWPX의 한글 호환 미확인 |
| Windows에서 SQLCipher·llama-cpp-python 빌드, CPU 명령어(AVX2) 사전 검사 | 위와 같음 |
| Argon2id 매개변수 실PC 지연·메모리 측정 | 초기값(m=64MiB, t=3) 그대로 |
| 125/150% 배율, 한국어 IME 실입력(AT-36) | 코드상 조합 중 Enter 차단만 구현 |
| 백업 복원 적용(교체)·다른 PC 복원·전원 중단 복구(AT-29·34) | 복원 검증(inspect)만 구현, 적용은 E 마일스톤 |
| 성능 목표 p95(폼 저장·목록, 1,000 사건) | 미측정 |
