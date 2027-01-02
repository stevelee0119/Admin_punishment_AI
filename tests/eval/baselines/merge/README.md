# 통합 기준 기록 (2027-01-02)

PR #3(`633abc4`)과 PR #4(`3f2e440`, 기록은 문서만 더한 `7404562`)를 같은 도구·같은 시각으로 기록한 규칙 골든 2,854건이 통합의 기준이다.
파일이 커서(각 18MB) 저장소에 넣지 않는다. 다시 만드는 법: 두 커밋을 작업본으로 꺼내 PR #3의 `scripts/golden.py`로
`python -I scripts/golden.py rules <출력> --now 2027-01-02T09:00 [--sets …]`. PR #4 작업본에서는 `pin_now`의 `late_when`을 `late`로 바꾼다.
대조: `python -I scripts/merge_check.py <PR#3> <PR#4> <합친 것>`.
