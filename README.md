# 징계업무 보조 AI (개발 시제품, A·B·C·D·E 구현, 법무 검토·Windows 실측 전)

육군 병 신규 징계사건의 정보를 대화로 정리하고, 누락·확인 필요 항목과 관련 원문을 안내하며 HWPX 초안을 만드는 오프라인 데스크톱 프로그램. 요구사항 정본은 `docs/PRD_상세설계_v5.0.md`, 작업 지침은 `CLAUDE.md`.

## 실행
```bash
cd backend && python3.14 -m venv .venv && .venv/bin/pip install -r requirements.lock.txt
cd ../apps/web && npm install && DA_USE_MOCK=1 npx vite          # http://127.0.0.1:5173 (개발 bridge 포함)
cd ../desktop && npm install && npx electron .                    # 데스크톱 셸(먼저 apps/web에서 vite build)
```
10단계 전체(사건 등록→조사→조사결과보고→의결요구·통지→위원회 심의·표결 집계→징계권자 조치→처분서 교부→집행 문서→결과 정리·종결)를 챗봇 질문 순서로 진행한다. 백업·복원·사건 삭제·인트라넷 서버 자동 업데이트(서명 확인)·PC 권장 사양 점검은 설정 화면에 있다.

AI 모델은 A.X 4.0 Light(skt, Apache-2.0) GGUF Q4_K_M 하나다. `scripts/prepare_llama_tools.sh --with-engine`으로 변환 도구를 준비한 뒤 `scripts/build_ax4_gguf.sh`로 공식 리비전을 내려받아 변환한다(`models/ax4/model-manifest.json`). 설치 파일에는 넣지 않고 별도 모델 묶음(설치 폴더 `models\ax4` 또는 `C:\ProgramData\DisciplineAssistant\models\ax4`)으로 배포한다. 모델이 없거나 실패하면 입력·저장·규칙·서식 기능은 유지된다(개발 프로필은 Mock 표시).

## 권장 사양(잠정)
Windows 11 64비트 · CPU 4코어 이상(AVX2) 권장 · 메모리 16GB 이상 · 여유 공간 15GB(AI 모델 묶음 포함, CLAUDE.md 2026-12-01). 운영 PC 실측 후 확정(`docs/adr/0003-C-E-구현-결정.md`).

## 구성
`backend/`(FastAPI·SQLCipher·규칙·HWPX·A.X 4.0 Light) · `apps/web/`(React, 디자인 시안 이식) · `apps/desktop/`(Electron) · `packages/bridge`·`packages/contracts`(IPC 허용 목록) · `packages/content/`(공개 법령 원문·서식·참고자료 패키지) · `scripts/` · `release/`(시험표·화면·실측) · `review/`(자료 요청표)

## 근거 자료 패키지(모두 `법무 검토 전`)
군인사법 · 군인 징계령 · 군인 징계령 시행규칙(별표·별지 18) · 국방부 군인·군무원 징계업무처리 훈령 제3084호(별표·별지 47, 별지 HWPX 원본 포함) · (국방부) 적극행정공무원 소명·소송 지원 지침 제2795호 · 국가공무원 복무·징계 관련 예규 제225호 제12장(참고) · 2022 징계업무편람(참고) · 연도별 파면·해임 통계 CSV(출처 확인 필요).
