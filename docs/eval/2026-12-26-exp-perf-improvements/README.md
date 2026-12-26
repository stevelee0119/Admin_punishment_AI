# 실험 브랜치 `exp/perf-improvements-1226` 구현·실측 보고서

- **기준 커밋**: `84e2e9b` (`v0.1.0-pilot.398` / 개발경과 갱신 직후)
- **브랜치**: `exp/perf-improvements-1226`
- **목적**: 성능 감사 결과 도출된 개선 방안을 **하드코딩 0건·구조 부채 최소화·기존 계약 하위 호환** 원칙으로 구현하고, 다른 에이전트(Claude)의 개선 결과와 1:1 비교 분석할 수 있도록 정량 지표와 미실시 항목을 투명하게 기록한다.

## 1. 구현 항목 요약

| 구분 | 파일 | 핵심 변경 | 스위치 / 하위 호환 |
|---|---|---|---|
| **A-1** | `backend/app/inference/llm.py` | `stream=True` 경로 `prefill≈`/`decode≈` 시간 분리 로깅 + 선택적 `on_token` 콜백 | 기존 호출 동작·출력 동일 |
| **A-2** | `backend/app/services/system.py` | 삭제된 `'입력 카드'` 안내 문구 → `'설정 › AI·PC 사양에서 ‘AI 사용’을 끄고 규칙만으로 진행'` | 문구 정합성 수정 |
| **A-3** | `scripts/diagnose_change_sets.py` | 봉인 문장 미출력 상태에서 `change*` 세트와 `dialogue_canon.json` 정합성 진단 | 읽기 전용 진단 도구 |
| **B-1** | `backend/app/inference/explainer.py`, `backend/app/api/routes_dialogue.py`, `packages/contracts/operations.json` | `_normalize_citations`·`_issues` 공통화 + `_SentenceVerifier` 문장 단위 검증 스트리밍 + `POST /v1/cases/{id}/messages/{mid}/explain/stream`(SSE) | 기존 `/explain` JSON 그대로 유지, `/explain/cancel` 중단 신호 공유 |
| **B-2** | `backend/app/retrieval/answer.py`, `backend/app/retrieval/guide.py` | 기탑재 `bge-reranker-v2-m3`를 교재 검색 `guide.find()`에 연결, `min_rerank` 무답 차단 필터·실패 폴백 | `DA_GUIDE_RERANK=0`으로 비활성화, `DA_GUIDE_MIN_RERANK=<숫자>` |
| **B-3a** | `backend/app/retrieval/idle.py` | `available_ram_gb()` + 여유 물리 메모리 `LOW_RAM_GB(2.0GB)` 미만 시 유휴 해제 `300초 → 30초` 단축 | 메모리 여유 시 기존 `300초` 동일 |
| **B-3b** | `backend/app/dialogue/morph.py` | `Kiwi(load_multi_dict=False)` 기본 전환(실측: **−181.5MB RSS, 로딩+첫 분석 2.5배 단축, 개발 743문장 100.00% 일치**) + `DA_MORPH_WORKERS` | `DA_MORPH_NO_MULTI=0`으로 원래 `multi.dict` 복원 |
| **C-2a** | `backend/app/dialogue/style.py` | `관형어미(ETM)+추상·사건 명사` 구문(`'~때린 사실'`) 비문 서술화(`'사실하였다'`) 방지 | Kiwi 품사열 기반 일반화 |
| **C-2b** | `backend/app/dialogue/engine_read.py` | `_loc()`의 2어절 제한 보완 — Kiwi 품사열로 3어절 이상 긴 부대/장소 명사구 확장 | 기존 날짜·때·이음말·꾸밈말 가드 유지 |
| **C-3** | `backend/app/dialogue/interpret.py` | 40자 긴 질문 라벨을 필드 이름표/핵심어(≤16자)로 정규화하는 `short_label()` | `DA_INTERPRET_SHORT_LABELS=1` (기본 끔) |

## 2. 정량 실측 비교 (Linux 4코어 · 15GB RAM 컨테이너)

### 2.1 Kiwi 경량화 (`kiwipiepy-model 0.26.0`)
사전 조사에서 `kiwipiepy-model 0.26.0`에는 언어 모델이 `cong.mdl`(88.51MB) 하나뿐이며(`knlm` 제외됨), `multi.dict`(11.51MB) 로드 여부가 메모리를 크게 좌우함을 확인했다.

| 측정 항목 | 기본 (`multi_dict=True`) | **`load_multi_dict=False` (적용)** | 변화 |
|---|---|---|---|
| 최대 메모리 (RSS) | `555.9 MB` | **`374.4 MB`** | **−181.5 MB (−32.7%)** |
| 로딩 시간 | `4.20 초` | **`1.60 초`** | **−2.60 초 (2.6배 단축)** |
| 첫 분석 시간 | `2.88 초` | **`1.21 초`** | **−1.67 초 (2.4배 단축)** |
| 개발 세트 743문장 추론 | `0.888 초` | **`0.771 초`** | **−13.2%** |
| 토큰열 100% 일치율 (743건) | 기준 | **`743 / 743` (100.00%)** | 차이 0건 |
| `morph` 5종 판정 일치율 (743건) | 기준 | **`743 / 743` (100.00%)** | 차이 0건 |

*참고*: `num_workers=1`은 로딩 시간만 `4.20 → 2.13초`로 줄고 RSS는 `555.6MB`로 변동 없었다. `load_typo_dict=False`는 RSS 절감이 `2.1MB`뿐이었다.

### 2.2 단위·계약·하드코딩·평가 검증

| 검증 항목 | 결과 |
|---|---|
| `scripts/check_hardcode.py` (한글 6자 기준) | **겹침 0건 통과** |
| `backend/tests/test_perf_improvements_1226.py` + `test_explain_cancel_1216.py` | **15 / 15 통과** (`8.20s`) |
| `tests/unit/bridge.test.mjs` (`operations.json` 포함) | **9 / 9 통과** (`0.23s`) |
| `scripts/eval_extraction.py --no-llm` (가상 56건) | 재현율 **`0.702`**, 정밀도 **`0.976`**, `wrong_value=0`, `forbidden=0` |
| `scripts/eval_search.py` | 재현율 **`1.000`** (`2,089 / 2,089`) |
| `scripts/eval_qa.py --quiet` | **`15 / 15`** (100%) |
| `scripts/eval_dialogue.py --no-llm` (`dialogue_dev` 164건) | **`153 / 2 / 9`** (`93.3%`, 중앙값 `0.1초`, 상위 5% `0.2초`) |

### 2.3 `change*` 세트 정합성 진단 (`scripts/diagnose_change_sets.py`, 규칙만 · 봉인 문장 미출력)

`dialogue_canon.json` 변형(`['base', 'defer', 'money', 'multi', 'notreq', 'officer']`)과 매칭되지 않는 사례(`missing_var`) 및 준비 단계 오류(`rc=0`)는 **전 세트 0건**이었다. 그러나 12-15 질문 구성·정상 답 변경 이후 6개 `change*` 세트 모두에서 **일관되게 높은 오기록(`10~25건`)** 이 재현되었다(`change5_holdout`의 `12 / 14 / 4`는 개발경과 보고서 수치와 일치).

| 세트 | 건수 | `missing_var` | 바르게 / 잘못저장 / 놓침 / 오류 | 정답률 | 응답 시간 (중앙값 / 상위 5% / 최대) |
|---|---:|---:|---|---:|---|
| `change_dev.json` | 61 | 0 | `22 / 24 / 15 / 0` | 36.1% | 0.1초 / 0.1초 / 0.2초 |
| `change_holdout.json` | 29 | 0 | `9 / 10 / 10 / 0` | 31.0% | 0.1초 / 0.1초 / 0.1초 |
| `change4_dev.json` | 60 | 0 | `19 / 25 / 16 / 0` | 31.7% | 0.1초 / 0.1초 / 0.1초 |
| `change4_holdout.json` | 30 | 0 | `9 / 10 / 11 / 0` | 30.0% | 0.1초 / 0.1초 / 0.1초 |
| `change5_dev.json` | 60 | 0 | `18 / 19 / 23 / 0` | 30.0% | 0.1초 / 0.1초 / 0.2초 |
| `change5_holdout.json` | 30 | 0 | **`12 / 14 / 4 / 0`** | 40.0% | 0.1초 / 0.1초 / 0.1초 |

*해석*: 준비 단계 실패가 아니라 선행 `canon` 상태와 기존 기대값(`expect`)의 불일치로 6개 세트 전체의 판정 기준선이 어긋나 있다. 클로드 개선안과 비교할 때는 `change*` 세트 재정렬 전까지 이 세트를 릴리스 간 회귀 비교에서 제외해야 한다.

## 3. 클로드 개선안과 비교 시 확인할 체크포인트 & 미실시 항목

- **이 환경에 `models/` 파일이 없어 `미실시`인 항목**:
  - 실제 A.X 4.0 Light 기준 봉인 4종(628건)에서 `load_multi_dict=False`, `DA_INTERPRET_SHORT_LABELS=1`, `style.py`/`engine_read.py` 구문 일반화 회귀 확인
  - 실제 `bge-reranker-v2-m3` 기준 교재/편람 `DA_GUIDE_RERANK=1` 및 `DA_GUIDE_MIN_RERANK` 무답 차단율(`4/6` 대비 개선 폭) 실측
  - 실제 A.X 기준 `/explain/stream` 첫 문장 도달 시간(TTFT) 단축 체감 측정
- **기타 `미실시`**: 전체 백엔드 pytest(2,671건), 웹 UI 스트리밍 화면 연동(`CitedAnswer.tsx`), E2E, Windows 16GB PC 및 한컴 한글 2018 실측
