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
| 시범 설치본 배포 | GitHub Release | v0.1.0-pilot.19(모델 포함, 1.6GB, SHA-256 44579660…1C15) |
| 변환 재현성 | CI 변환 결과와 로컬 변환 결과 비교 | 크기 동일(1,522,796,896바이트), sha256 다름(로컬 c06a9c02…, CI 76bc2f0d…). 각 설치본은 자기 manifest의 해시로 무결성을 확인하므로 동작에는 문제없음. 바이트 단위 재현 변환은 확인 필요 |
| 설치본 백엔드 + Kanana(Linux) | 같은 점검 + 모델 지정 | 통과: DA_READY 2.6초, Kanana 추출 동작(첫 응답 10.3초, 로딩 포함) |
| 설치본 결함 수정 | — | 설치본을 실제로 만들어 발견: 운영 프로필 초기 자료 미설치, 자원 경로, pkg_resources 시작 실패, 진입점 상대 import, numpy·llama_cpp 모듈 누락 → 모두 수정 |
| Electron(Xvfb) 실행·백엔드 연결 | Playwright `_electron` | 최초 설정 화면 표시. Chromium 구성요소 업데이트 외부 연결을 발견해 차단 스위치 추가 후 재실행에서 외부 연결 없음 |
| 질문별 추출(규칙+Kanana), 1~10단계 가상 53문장·기대값 107 | `scripts/eval_extraction.py` | 규칙만 재현율 0.701·정밀도 0.974 → 규칙+Kanana **1.000·0.982**, 틀린 값 0, 금지 위반 0, 응답 중앙값 6.2초·p95 14.7초 (`release/kanana-extraction-eval-dev.json`). 기대 밖 값 2건(문맥상 개연성 있는 추정: 수사 종료 통보→통보 구분 '수사기관', 군인권지키미 요청→적법성심사 '적용'). 개선 규칙을 같은 세트의 오류에서 만들었으므로 낙관적이며 실제 업무 문장으로 재측정 필요 |

## 미실시
| 항목 | 이유 |
|---|---|
| Windows 11 클라이언트에서 설치 파일 실행(설치 마법사·바탕화면 실행)·인터넷 차단 환경·한컴 한글에서 별지6·6의2·9·16·16의2·17 채움 결과 열기·인쇄 | Windows·한글 없음 |
| 운영 PC에서 Kanana 응답 시간·메모리 실측(권장 사양 확정) | 운영 PC 없음. 권장 사양은 개발 실측 기반 잠정값 |
| 실제 업무 문장 기준 추출 평가 | 가상 문장으로 측정함. 실제 업무 문장 예시 확보 후 별도 세트로 재측정 |
| 법무 검토(통지 기간·정족수·경중 순서·적법성심사 적용·집행 계산) | 검토 결과 없음 → 모두 '확인 필요' |
| 배포 서명 키 | 발급 도구(`scripts/update_keys.py`·`sign_update.py`) 완성·종단 시험 통과. 실제 배포 키는 발행 담당자가 발급(미발급) |
| 실제 전원 차단 중 복원 | journal 상태별 되돌림만 시험 |
