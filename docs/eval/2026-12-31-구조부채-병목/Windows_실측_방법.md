# Windows 실측 방법 — 후보(고칠 칸 가리기 일반화 + 정정 전용 AI 읽기)

채택 판정은 Windows(사용자 PC, 실제 A.X)에서 잰 수치로만 한다(사전 기준 `사전기준.md` 2·3절).
이 클라우드 세션은 사용자 PC에 연결되지 않아(연결 요청이 승인되지 않음) 아래 측정은 **미실시**다.

## 준비
- 저장소 폴더에서 이 브랜치를 받는다. 모델은 `models\ax4`(배포본과 같은 파일), 백엔드 가상환경은 `backend\.venv`.
- 다른 프로그램(설치본·백엔드 시험·화면 흐름 시험)을 함께 돌리지 않는다(응답 시간이 섞이고, 동시에 돌리면 멈춘 사례가 있다).

## 명령 (PowerShell, 저장소 폴더)
```powershell
$py  = "backend\.venv\Scripts\python.exe"
$out = "docs\eval\2026-12-31-구조부채-병목\windows"

# 1) 현행(이 브랜치 그대로) — 개발 6종 + 봉인 6종, 실제 A.X
& $py -I scripts\measure_suite.py run --tag base --out $out

# 2) 후보를 입힌다(코드에 반영하지 않고 패치로 둔 것)
git apply docs\eval\2026-12-31-구조부채-병목\후보_정정읽기.patch

# 3) 후보 ① 규칙 일반화만(스위치 끔)  ② 정정 전용 AI 읽기까지(스위치 켬)
& $py -I scripts\measure_suite.py run --tag rule  --out $out
& $py -I scripts\measure_suite.py run --tag fixai --out $out --env DA_FIX_AI=1

# 4) 사례별 비교(봉인 세트는 판정과 합계만 나온다)
& $py -I scripts\measure_suite.py compare --out $out base rule
& $py -I scripts\measure_suite.py compare --out $out base fixai

# 5) 패치를 되돌린다(채택 여부는 결과를 보고 정한다)
git apply -R docs\eval\2026-12-31-구조부채-병목\후보_정정읽기.patch
```
- 중간에 끊기면 같은 명령을 다시 돌린다(끝난 세트는 건너뛴다). 한 번에 약 1시간 반~2시간(12-12 실측 기준 추정, 이번에 재지 않음).
- 결과 폴더의 `*.verdicts.json`(사례 id → 판정)과 `*.log`(합계·응답 시간)만 남기면 된다. 봉인 세트의 문장은 어디에도 적히지 않는다.

## 판정
`사전기준.md` 3절 네 가지를 모두 넘으면 정정 전용 AI 읽기를 기본 켬으로 반영하고, 하나라도 못 넘으면
`docs/eval/채택하지_않은_방안.md`의 해당 줄('판정 대기')을 결과 수치로 고친다.
