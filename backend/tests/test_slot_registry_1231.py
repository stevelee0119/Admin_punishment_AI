"""칸 등록부(2026-12-31 구조 정리): 질문 하나에 딸린 것을 한 줄에 두고, 빠뜨린 표가 없는지 시험이 본다.

예전에는 5~10단계 질문을 더할 때 읽기 분기·SLOTS·모름 표·날짜 표를 따로 고쳐야 했다(2026-12-31 '통지서 도달일' 질문: 4개 파일 8곳).
"""
from app.dialogue import copy as C
from app.dialogue import engine_slots as ES
from app.dialogue import late
from app.domain.fields import FIELDS


def test_every_late_slot_has_a_reader_and_question_text():
    for slot, spec in late.SPECS.items():
        assert callable(spec.read), slot
        assert slot in C.ASK, f"{slot}: 질문 문구(copy.ASK)가 없다"
    assert late.SLOTS == frozenset(late.SPECS)


def test_unknown_and_date_fields_are_real_case_fields():
    for slot, spec in late.SPECS.items():
        for key in spec.unknown:
            assert f"case/{key}" in FIELDS, f"{slot}: 사건 칸 {key}가 없다"
        if spec.date:
            key, _need_time = spec.date
            assert FIELDS[f"case/{key}"].type in ("date", "datetime"), slot
            assert spec.unknown == (key,), f"{slot}: 날짜 질문은 모른다고 하면 그 날짜 칸을 '모름'으로 둔다"
        if spec.date_only:
            assert FIELDS[f"case/{slot}"].type == "date", slot


def test_unknown_slot_reads_nothing():
    assert late.answer("no_such_slot", None, {"members": []}, "아무 말", {}) == ([], [], None, [])


def test_early_and_late_registries_do_not_overlap():
    assert not (set(ES._READERS) & late.SLOTS)
    assert all(callable(f) for f in ES._READERS.values())
