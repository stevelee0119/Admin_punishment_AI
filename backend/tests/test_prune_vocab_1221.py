"""검색 모델 낱말 표 줄이기(scripts/prune_gguf_vocab.py)의 남기는 기준 — 글자 종류로만 정한다(2026-12-21)."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("prune_gguf_vocab", Path(__file__).resolve().parents[2] / "scripts/prune_gguf_vocab.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


def test_korean_english_digits_symbols_and_hanja_are_kept():
    for word in ("▁징계위원회", "ᄀ", "ㅋㅋ", "▁CCTV", "km", "0.08", "%", "①", "㎡", "·", "「", "懲戒", "▁", "\u00ad", "ㆍ"):
        assert all(P.kept_char(c) for c in word), word


def test_other_scripts_are_dropped():
    for word in ("▁日本語の", "é", "Привет", "مرحبا", "ｆｕｌｌ", "ไทย"):
        assert not all(P.kept_char(c) for c in word), word


def test_special_tokens_and_the_lowest_score_stay_whatever_their_letters():
    tokens = ["<s>", "<pad>", "</s>", "<unk>", "▁징계", "の", "ж", "é", "<mask>"]
    scores = [0.0, 0.0, 0.0, 0.0, -5.0, -6.0, -20.0, -7.0, 0.0]
    types = [3, 3, 3, 2, 1, 1, 1, 1, 3]
    # 특수 기호는 모두, 보통 낱말은 글자 종류로, 가장 낮은 점수의 낱말('모르는 글자' 점수의 기준)은 글자와 상관없이 남긴다
    assert P.keep_ids(tokens, scores, types) == [0, 1, 2, 3, 4, 6, 8]


def test_kept_order_is_the_original_order():
    tokens = ["<s>", "가", "あ", "나", "b"]
    assert P.keep_ids(tokens, [0, -1, -2, -3, -9], [3, 1, 1, 1, 1]) == [0, 1, 3, 4]
