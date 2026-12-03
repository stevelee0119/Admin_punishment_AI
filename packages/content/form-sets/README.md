# 서식 묶음(form-sets)

우측 문서 초안과 HWPX 내보내기에 쓰는 **공식 서식 파일과 채울 위치**를 선언하는 곳이다.
지금은 `mnd-hunryeong-3084`(국방부 군인·군무원 징계업무처리훈령 별지, 2025. 9. 19. 개정)를 쓴다.
육군 규정 서식이 들어오면 새 묶음을 만들어 **통째로 바꿔** 쓴다.

## 구성

`<묶음 이름>/formset.json`

| 항목 | 뜻 |
|---|---|
| `set_id` | 묶음 이름(폴더 이름과 같아야 함) |
| `name` | 화면 이름표 앞부분(예: `국방부 군인·군무원 징계업무처리훈령`) |
| `source` | 근거 규정(법령 ID, 이름, 개정일) |
| `review_state` | `under_review`(법무 검토 전, 작성 완료 막음) 또는 `reviewed` |
| `forms[]` | 서식 하나씩 |
| `not_wired` | 규정에 있으나 지금 대화가 그 상황을 만들지 않아 쓰지 않는 서식(기록용) |

`forms[]`의 항목:

| 항목 | 뜻 |
|---|---|
| `doc` | 앱 안 문서 번호(D09 등). 이력·화면에서 쓰는 키 |
| `role` | 업무 역할. 앱은 역할마다 '쓸 값'을 만든다(아래 표) |
| `kind` | `official_public`(서식 파일에 채움) 또는 `attachment`(서식이 가리키는 붙임 문서, 양식 없음) |
| `label` | 서식 이름표(예: `별지 제1호서식`). 붙임은 붙임 이름 |
| `note` | 붙임 문서 설명(서식이 지정했는지 등) |
| `title` | 문서 제목 |
| `file` | 서식 HWPX. `packages/content` 기준 상대 경로, 묶음 폴더 안 파일은 `./이름.hwpx` |
| `sha256` | 서식 파일 해시(파일이 바뀌면 점검에서 걸림) |
| `steps`, `also_steps` | 보여 줄 단계(첫 값이 주 단계) |
| `condition` | 보여 줄 조건 키: `always`, `not_proceed`, `request`, `warning`, `victim_result` |
| `preview` | 화면 항목 미리보기(이름표, 값 이름) |
| `anchors` | 값 이름 → 서식 안 위치 |

앵커 종류(`backend/app/documents/official.py`):

- `{"cell": "소 속", "dir": "right"|"below"}` 머리글 칸 옆·아래 **빈칸**에 쓴다. 칸에 작성요령 문구가 있으면 `"guide": "원래 문구"`를 적어야 쓴다. 같은 머리글이 여러 번이면 `"결  과#2"`처럼 순번. 칸 안 문단마다 안내 글자가 있으면 `"guide_lines": ["(현재)", "(혐의 당시)"]`(각 문단 끝에 값을 잇는다).
- `{"after": "소    속 :"}` 표지 문구 뒤의 빈 공백에 쓴다. 표지가 문서에 한 번만 있어야 한다(`para`/`within`으로 범위를 좁힘). `tail`은 뒤 글자와의 간격, `newline`은 다음 줄에 쓰기.
- `{"token": "○ ○ ○"}` 자리 표시 문구를 값으로 바꾼다. 값이 없으면 자리 표시를 그대로 두고, `blank_if_empty`이면 지운다.
- `{"lines_after": "1. 비행건명"}` 머리말 다음의 빈 문단에 줄을 쓴다.
- `{"box": "대상 여부("}` 그 문구가 있는 칸의 `[ ]` 중 하나에 √(값은 0부터 센 번호).

값을 쓸 자리가 빈칸·안내 문구가 아니면 오류로 멈춘다(서식 개정 감지). 값이 없으면 서식을 비워 두고 화면에만 '빈 내용'으로 알린다.

## 역할 목록

| role | 문서 |
|---|---|
| `stop_notice` | 징계등 절차 진행 중지 통보서 |
| `stop_decision` | 징계절차 중지결정서 |
| `fact_report` | 징계혐의 사실조사결과 보고 |
| `fact_attachment` | 붙임 「징계혐의사실」 |
| `confirmation` | 확인서 |
| `warning` | 경고장 |
| `request_notice` | 징계의결등 요구 고지서 |
| `attendance_notice` | 출석통지서 |
| `resolution` | 징계등 의결서 |
| `disposition` | 징계처분서 |
| `disposition_attachment` | 처분서의 ‘징계대상사실’ 붙임 |
| `receipt` | 수령증 |
| `result_notice` | 징계처분등 결과 통보서(피해자) |
| `case_record` | 징계(원심)사건기록 |

역할별로 만드는 값 이름은 `backend/app/documents/catalog_*.py`의 채움 함수에 있다. 새 역할이 필요하면 채움 함수와 `service.ROLES`에 추가한다.

## 육군 규정 서식 묶음을 추가하는 방법

1. `mnd-hunryeong-3084` 폴더를 복사해 새 이름(예: `army-regulation-XXXX`)으로 만들고 `set_id`·`name`·`source`를 고친다.
2. 육군 서식 HWPX 파일을 새 폴더에 넣고 `file`을 `./파일이름.hwpx`로 적는다(HWP는 한글에서 HWPX로 저장).
3. 서식마다 `role`·`label`·`title`·`steps`·`condition`을 정하고, 그 역할의 값 이름마다 `anchors`를 서식 문구에 맞게 적는다. 서식에 없는 칸의 값 이름은 지운다.
4. 해시를 적고 점검한다: `backend/.venv/bin/python -I scripts/check_form_sets.py <새 이름> --write-sha` → 문제 0건이어야 한다.
5. 실행 환경 변수 `DA_FORM_SET=<새 이름>`으로 바꾼다(기본값은 `mnd-hunryeong-3084`).

**고른 묶음에 없는 역할의 문서는 화면에 나오지 않는다.** 다른 묶음(예: 국방부 훈령)의 서식으로 대신 채우지 않는다.
서식에 없는 별지 번호를 붙이거나 임의 양식을 만들지 않는다. Linux 시험 결과로 한글 2018 호환을 통과 처리하지 않는다.
