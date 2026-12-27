# 질문 단위 재편 — 결과 기록(2026-12-27)

구조 부채 해소 작업(사용자 결정 '질문 단위로 재편', 설계서 `docs/superpowers/specs/2026-12-27-질문단위재편-design.md`, 계획 `docs/superpowers/plans/2026-12-27-질문단위재편.md`)의 결과다.
시작 커밋 `7ec638a`, 작업 브랜치 `claude/question-registry`(클라우드 세션에서는 `claude/question-registry-ln19vc`).

**동작은 바꾸지 않았다.** 예외는 1단계의 한 가지(틀린 종류의 값에 서버 오류 500 대신 400)와 로그 추가뿐이다. 규칙·정규식·낱말 목록·AI 지시문·질문 문구·질문 순서는 자리만 옮겼다.

## 1. 무엇이 바뀌었나

| 단계 | 내용 | 커밋 |
|---|---|---|
| 0 | 안전망: 골든 비교 도구 고치기(AI 토막 전송 기록·되돌림, 시각 고정, 봉인 사례 칸별 해시), 보충 사례(정상 답 경로 12종·질문 85종 × 답 8꼴 686건·되묻기/고치기 흐름 64건), 질문 목록 확정 | `2e4c7db`·`a07b7ae` |
| 1 | 틀린 종류의 값에 500 대신 400(본문 열쇠마다 수·목록·객체·null을 넣는 시험), 기록 없이 넘기던 실패를 로그에 | `630795c` |
| 2 | 질문 정의 묶음 `dialogue/questions/`(질문 이름 97개), 엔진 쪽 표 11개를 정의의 성질로 | `c3e5b5c` |
| 3 | 5~10단계 답 읽기(`late.answer` 587줄·가지 37개)와 '모름' 처리를 질문별 함수로 | `5b4504e` |
| 4 | 1~4단계 답 읽기(`engine_slots._answer` 431줄·가지 46개)와 '모름' 처리를 질문별 함수로 | `72dca68`·`86618be` |
| 5 | 질문 순서(`plan.next_question` 229줄)를 단계 모듈의 `order`로, `plan.py`는 얇은 앞면 | `c1acb1b` |
| 6 | 엔진의 질문 이름 분기를 정의의 성질·`claim`·'모름' 특례로 | `31925ef` |
| 7 | 턴 상태 `_Turn`을 이름·형이 적힌 칸으로(dataclass slots, 52칸) | `3961599` |
| 8 | 순환 import 0, API 등록 함수 나누기, 함수 안 import를 맨 위로 | `377857a` |

## 2. 전후 지표

`backend/app` 전체를 구문 분석해 센 값이다(`7ec638a` → 8단계 커밋).

| 지표 | 전 | 후 |
|---|---|---|
| 200줄 넘는 함수 | 6개 | 0개 |
| 100줄 넘는 함수 | 13개 | 9개 |
| 가장 큰 함수 | `late.answer` 587줄 | `engine._turn_interpret` 186줄 |
| 대화 모듈의 질문 이름 비교(`questions/` 밖) | 187곳 | 48곳(턴 흐름 이름 + 허용 목록 23곳) |
| 함수 안 import | 312줄 | 45줄(줄마다 까닭) |
| 함수 안 import로 서로 부르는 대화 모듈 짝 | 12 | 0(허용 목록 없음) |
| `late.py` / `engine_slots.py` / `plan.py` | 1,441 / 973 / 641줄 | 798 / 511 / 51줄 |
| `questions/`(새 묶음) | 없음 | 15개 파일 3,139줄 |
| 코드 줄 수(`backend/app`) | 33,306 | 34,796 |

줄 수는 줄지 않았다(+4.5%). 큰 함수를 질문별 함수로 나누면서 함수 머리·설명이 늘었고, 지운 코드는 닿지 않던 가지와 중복 도우미 정도다. 이 작업이 줄인 것은 '한 질문을 고치려면 읽어야 하는 범위'다.

남은 100줄 넘는 함수 9개: `engine._turn_interpret`(186)·`_turn_slot`(134), `routes_dialogue._register_answers`(141)·`_register_turns`(124), `change.check`(127), `revise._typed_claim`(113), `routes_documents._register_hangul`(107), `extract.rule_extract`(105), `engine_read._change_items`(103). 턴 단계 두 개는 4단계 '달라진 점'의 고유 처리가 여러 지점에 걸쳐 있어 남았다(설계서 §4.4, 허용 목록으로 관리).

## 3. 층과 지키는 시험

```
① 바탕        domain · copy · when · shape · style · concrete · morph · duty · charges · intent · cells · frames
② 읽기 도우미  engine_text · engine_base · engine_ctx · engine_read · engine_slots · early · late · place · revise · change
③ 질문        questions/  (정의 · 답 읽기 · '모름' · 순서)
④ 질문을 쓰는 쪽 plan(얇은 앞면) · interpret · engine_msgs · engine_public · engine_interp
⑤ 턴 흐름      engine
```

`backend/tests/test_question_registry.py`(구조 시험 18개)가 지키는 것:

- 코드가 만드는 질문 이름은 모두 정의가 있고, 묻는 질문은 `copy.ASK`에 글이 있다. 읽기 없는 질문은 되묻기·끝 표시뿐이다.
- `questions/`는 엔진을 거꾸로 부르지 않고, 모든 예외를 잡는 `except`(멈추기 신호를 삼킴)가 없다. 단계 모듈은 이름을 적어 불러온다(설치본 묶음).
- 아래 층은 맨 위 import로 위 층에 닿지 않는다. 함수 안 import로 서로 부르는 짝은 0이다.
- 질문 이름을 모은 표는 `questions/` 밖에 없다(문구·칸 이름 표 7개만 허용). 옮긴 표·함수가 되살아나지 않는다.
- `questions/` 밖의 질문 이름 비교는 턴 흐름 이름 6개와 허용 목록(자리·횟수·까닭)뿐이고 줄어들기만 한다.
- `plan.py`에는 `next_question`만 정의한다. 순서 함수가 내는 이름은 모두 답 읽기가 있다.
- `_Turn`은 정의된 52칸만 담는다. 단계 함수가 쓰는 이름은 모두 정의에 있고 안 쓰는 칸은 없다.
- 함수 안 import는 까닭이 적힌 것만 둔다.

## 4. 8단계에서 푼 순환

| 짝 | 푼 방법 |
|---|---|
| `change` ↔ `revise` | 한자어 수 읽기(`_SINO`·`_sino`)를 `revise`로. `change`가 `revise`를 맨 위에서 부른다 |
| `interpret` ↔ `engine_interp`(엔진을 거쳐) | 앞 질문 도우미 6개(`_FIX_CUE`·`PREV_MAX`·`_slot_paths`·`_prev_targets`·`_path_value`·`_known_path`)를 `interpret`로. `interpret`는 도우미가 정의된 아래 모듈을 바로 부른다 |
| `place` → `engine`·`late` | `strip_filler`·`record_sentence`를 정의된 모듈(`engine_slots`·`engine_text`)에서, `late`는 맨 위에서 |
| `engine_read` → `change` | 맨 위에서 |
| `interpret` → `plan`·`place` | 맨 위에서(5단계에서 `plan → engine`이 없어져 가능해짐) |
| `charges` ↔ `duty` | 돈·물건을 받은 일의 꼴(`MONEY_RECEIPT`)을 `duty`로 |

옮긴 이름은 원래 모듈이 다시 내보내므로 부르는 곳과 시험은 그대로다.

남긴 함수 안 import 45줄의 갈래: 무거운 모듈·OS별 모듈(`llama_cpp`·`numpy`·`kiwipiepy`·`ctypes`) 23, 순환(문서 값 만들기 `catalog_b2`↔`catalog_c`↔`catalog_forms`, `advice`↔`catalog_c`, `late`·`questions/ask` → `services`, `catalog_c` → 엔진) 7, 까닭이 원래 적혀 있던 것 13, 선택 기능 1, 지역 변수와 같은 이름 1.
문서 값 모듈들의 순환은 이번 범위(대화 모듈) 밖이라 풀지 않았다.

시험이 바꿔 끼우는 이름 8개(`pinned`·`verify_file`·`physical_cores`·`extract_items`·`content_root`·`MIGRATIONS_DIR`·`import_hangul`·`_charge_names`)는 올리되 모듈을 거쳐 부르게 했다. `from X import 이름`으로 올리면 바꿔 끼우기가 듣지 않는다(전체 시험에서 3건 실패로 확인하고 고침).

## 5. 확인

| 확인 | 결과 |
|---|---|
| 규칙 골든 2,854건(1~10단계 전체 흐름, 문서 미리보기, 평가 세트 28종) | 단계마다 같음(다름 0). 7·8단계는 Linux에서 6단계 커밋 대비 |
| 차등 비교(3~6단계, 옮기기 전후의 함수를 같은 입력으로) | 답 읽기 308,074회 + 63,022회, 질문 순서 1,422,000회, 의무 조항·'모름' 862건 모두 다름 0 |
| 백엔드 전체 시험 | 2,749 통과·3 건너뜀(Linux, 8단계 커밋). 기대 결과를 고친 시험 없음 |
| 웹 단위·node 단위 | 67 통과 · 27 통과(2 건너뜀: 이 환경에 makensis 없음) |
| 화면 흐름 5종(walkthrough·forms·recover·later·errors) | 통과(Linux, 개발 Mock) |
| API 경로 목록 | 84개, 이름·등록 순서가 나누기 전과 같음 |
| 모든 모듈을 새 프로세스로 따로 불러오기 | 통과(어느 모듈을 먼저 불러도 순환으로 실패하지 않음) |
| 앱 시작 시간(앱 만들기까지, 7회 중앙값) | 2.05 → 2.12초(103%, Linux 4코어) |

AI 경로 확인은 §6에 따로 적는다.

시험에서 부르는 자리만 바꾼 곳: `L.answer`·`E._answer` → `QS.answer` 15곳, `late.SLOTS`·`late.unknown` → 정의 2곳, 허용 목록의 함수 이름 1곳(`engine_interp._slot_paths` → `interpret._slot_paths`).

## 6. AI 경로 확인

실제 A.X 모델로 6단계 커밋의 AI 입출력을 기록해 최종 코드에서 되돌리는 확인을 진행 중이다(클라우드 4코어, 정상 경로 흐름 하나에 약 15분). 결과는 끝나는 대로 이 절에 적는다.

## 7. 옮기다 찾은 것(동작은 그대로 두었다)

고치지 않고 그대로 옮겼다. 고칠지는 사용자 결정이 필요하다.

1. **같은 질문을 세 번 되풀이하면 넘어가는 처리가 5~10단계에서는 네 질문만 칸을 '모름'으로 둔다**(위원회·의결요구일·찾아오는 방법·특별 사정). 예전 표에 그 넷만 있었다. 12-13 결정('세 번째로는 묻지 않고 그 칸을 모름으로 두고 넘어간다')과 다르다. 정의에 `unknown_early`로 그대로 옮기고 표시해 두었다.
2. 횟수만 말한 답을 거르는 가지가 두 번 적혀 있었고 둘째는 닿지 않는 코드였다(하나로 합침 — 동작 같음).
3. 예시 표의 `final_confirmed`는 질문 이름이 아니고 한 번도 쓰이지 않던 항목이었다(지움).
4. 묻지 않는데 코드에 남은 이름: `points`(삭제된 질문), `vehicle`·`action_date`(읽기만 하는 이름), `changes`(만들지 않는 이름). 저장된 예전 대화가 가리킬 수 있어 '묻지 않는 이름'으로 등록만 했다.
5. `engine_slots.py`에 `_CHANGE_REQ`가 두 번 정의되어 있다(154줄·493줄, 서로 다른 정규식). 모듈을 다 읽고 나면 뒤의 것만 남아, 앞의 것을 쓰려던 함수도 뒤의 것을 쓴다. 옮기지 않았고 동작도 그대로다.
6. 12-26 '멈추기' 뒤로 골든의 AI 되돌리기가 조용히 규칙 경로만 돌고 있었다(0단계에서 도구를 고침: 테이프에 없는 입력이 있거나 AI 호출이 0건이면 실패).

## 8. 하지 않은 것

- 문서 값 모듈(`documents/catalog_*`)의 순환 풀기, `documents/service.py`·`official.py`의 큰 함수: 범위 밖.
- 턴 단계 함수 두 개(`_turn_interpret`·`_turn_slot`)를 더 나누기: '달라진 점'의 고유 처리를 훅으로 빼야 하는데, 쓰는 곳이 하나뿐인 훅을 만들지 않기로 했다(설계서 §4.4).
- Windows에서의 확인(전체 시험·설치본·화면): 7·8단계는 Linux에서만 확인했다. **미실시.**
