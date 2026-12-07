"""Offline synthetic tests of an unwired candidate, not actual NLI/human gold."""
import hashlib
import pytest
from experiments.structured_table_checker import (
    Held, parse_table, lookup_cell, compare_numeric_cell,
)


TABLE = "\n  | 표본 | 측정값 | 분류 |\r\n  | --- | ---: | :--- |\r\n  | 가상체 가 | 8 cm | 알파형 |\r\n  | 미등록체 나 | 80 cm | 베타형 |\r\n"


def compare(source=TABLE, **kwargs):
    return compare_numeric_cell(source, subject_column="표본", value_column="측정값",
                                row_key="가상체 가", expected_value="8 cm", **kwargs)


def test_original_table_row_header_and_cell_offsets_are_exact_unicode_spans():
    result = compare()
    assert result["status"] == "supported_cell"
    assert result["source_sha256"] == hashlib.sha256(TABLE.encode()).hexdigest()
    for span in result["evidence"].values():
        assert TABLE[span["start"]:span["end"]] == span["text"]
    assert result["evidence"]["subject_cell"]["text"] == "가상체 가"
    assert result["evidence"]["value_cell"]["text"] == "8 cm"
    assert result["world_truth_judgment"] is False
    assert result["nli_prediction"] is None
    assert result["automatic_completion_allowed"] is False


def test_unicode_offsets_are_codepoints_and_still_exact_with_emoji():
    table = TABLE.replace("가상체 가", "🧪 가상체 가")
    result = compare_numeric_cell(table, subject_column="표본", value_column="측정값",
                                  row_key="🧪 가상체 가", expected_value="8 cm")
    assert result["status"] == "supported_cell"
    for span in result["evidence"].values():
        assert table[span["start"]:span["end"]] == span["text"]


def test_eight_is_not_eighty_and_numeric_representation_does_not_round():
    result = compare_numeric_cell(TABLE, subject_column="표본", value_column="측정값",
                                  row_key="가상체 가", expected_value="80 cm")
    assert result["status"] == "mismatch"
    result = compare_numeric_cell(TABLE, subject_column="표본", value_column="측정값",
                                  row_key="가상체 가", expected_value="8.000 cm")
    assert result["status"] == "supported_cell"
    result = compare_numeric_cell(TABLE, subject_column="표본", value_column="측정값",
                                  row_key="가상체 가", expected_value="8.0001 cm")
    assert result["status"] == "mismatch"


@pytest.mark.parametrize("observed,expected", [("17개", "17개"), ("0.125 kg", "0.125kg"),
    ("-2.50 m/s", "-2.5 m/s"), ("8%", "8 %"), ("23℃", "23 ℃")])
def test_unseen_scalar_values_without_fact_dictionary(observed, expected):
    table = f"| 임의 이름 | 임의 속성 |\n| --- | --- |\n| 보지못한대상 | {observed} |"
    result = compare_numeric_cell(table, subject_column="임의 이름", value_column="임의 속성",
        row_key="보지못한대상", expected_value=expected)
    assert result["status"] == "supported_cell"


@pytest.mark.parametrize("expected", ["8 m", "80 mm", "8", "8 CM", "0.08 m"])
def test_units_are_literal_and_never_converted(expected):
    result = compare_numeric_cell(TABLE, subject_column="표본", value_column="측정값",
        row_key="가상체 가", expected_value=expected)
    assert result["status"] == "held" and result["reason"] == "unit_mismatch_no_conversion"


def test_column_order_is_explicit_not_positional_or_semantic_guessing():
    swapped = "| 측정값 | 분류 | 표본 |\n| --- | --- | --- |\n| 8 cm | 알파형 | 가상체 가 |"
    assert compare(swapped)["status"] == "supported_cell"
    assert lookup_cell(swapped, subject_column="측정값", value_column="표본", row_key="가상체 가")["status"] == "held"
    assert lookup_cell(swapped, subject_column="대상", value_column="길이", row_key="가상체 가")["status"] == "held"


@pytest.mark.parametrize("extra", ["| 가상체 가 | 9 cm | 감마형 |", "| 가상체 가 | 8 cm | 알파형 |"])
def test_duplicate_key_is_held_even_when_values_happen_to_agree(extra):
    assert compare(TABLE.rstrip()+"\n"+extra)["reason"] == "duplicate_row_key"


@pytest.mark.parametrize("source", [
    "| 가상체 가 | 8 cm |",
    "| 표본 | 측정값 |\n| 가상체 가 | 8 cm |",
    "| 표본 | 측정값 |\n| --- | --- |\n| 가상체 가 | 8 cm | 여분 |",
    "| 표본 | 측정값 |\n| --- | --- |\n| 가상체 가 | |",
    "| 표본 | 표본 |\n| --- | --- |\n| 가상체 가 | 8 cm |",
    "| Name | name |\n| --- | --- |\n| 가상체 가 | 8 cm |",
    "| 2026 | 2027 |\n| --- | --- |\n| 가상체 가 | 8 cm |",
    "| 표본 | 측정값 |\n| --- | --- |\n\n| 가상체 가 | 8 cm |",
    "본문\n| 표본 | 측정값 |\n| --- | --- |\n| 가상체 가 | 8 cm |",
    "| 표본 | 측정값 |\n| --- | --- |\n| <td colspan=2>가상체</td> | 8 cm |",
    "| 표본 | 측정값 |\n| --- | --- |\n| 가상체\\|가 | 8 cm |",
    "| 표본 | 측정값 |\n| --- | --- |\n| 가상체 가 | [8 cm](https://example.invalid) |",
])
def test_malformed_or_ambiguous_markup_is_never_repaired_into_facts(source):
    assert compare(source)["status"] == "held"
    with pytest.raises(Held):
        parse_table(source)


@pytest.mark.parametrize("value", ["8e2", "8E+2", "8×10^2", "8–9 cm", "8-9 cm", "약 8 cm", "~8 cm",
    "8±1 cm", "8 cm 이상", "8 cm [1]", "1,000 cm", "NaN", "Infinity", "+8 cm", "08 cm", "8 m2"])
def test_scientific_notation_ranges_annotations_and_uncertainty_are_held(value):
    table = f"| 표본 | 측정값 |\n| --- | --- |\n| 가상체 가 | {value} |"
    assert compare(table)["status"] == "held"


@pytest.mark.parametrize("value", ["8cm이상", "8개미만", "8kg정도", "8%가량", "8m내외", "8 cm씩", "8여개", "8cm부터", "8cm까지"])
def test_attached_bounds_and_approximation_do_not_become_fake_units(value):
    table = f"| 표본 | 측정값 |\n| --- | --- |\n| 가상체 가 | {value} |"
    result = compare_numeric_cell(table, subject_column="표본", value_column="측정값",
                                  row_key="가상체 가", expected_value=value)
    assert result["status"] == "held"


@pytest.mark.parametrize("header", ["측정값(cm)", "측정값 / cm", "측정값 단위", "측정값 %"])
def test_header_unit_is_not_guessed_or_silently_discarded(header):
    table = f"| 표본 | {header} |\n| --- | --- |\n| 가상체 가 | 8 |"
    result = compare_numeric_cell(table, subject_column="표본", value_column=header,
                                  row_key="가상체 가", expected_value="8")
    assert result["reason"] == "header_unit_or_scope_not_resolved"


def test_exact_row_name_never_matches_substring_alias_or_altered_scope():
    for key in ("가상체", "가상체 가 ", "가상체  가", "가상체 나"):
        assert lookup_cell(TABLE, subject_column="표본", value_column="측정값", row_key=key)["status"] == "held"
    assert lookup_cell(TABLE, subject_column="표본", value_column="표본", row_key="가상체 가")["status"] == "held"


def test_non_numeric_cell_can_be_located_but_not_presented_as_numeric_support():
    located = lookup_cell(TABLE, subject_column="표본", value_column="분류", row_key="가상체 가")
    assert located["status"] == "located" and located["evidence"]["value_cell"]["text"] == "알파형"
    assert compare_numeric_cell(TABLE, subject_column="표본", value_column="분류",
        row_key="가상체 가", expected_value="알파형")["status"] == "held"


def test_bare_numbers_are_locatable_but_not_supported_without_validated_unit_schema():
    table = "| 표본 | 측정값 |\n| --- | --- |\n| 가상체 가 | 8 |"
    assert lookup_cell(table, subject_column="표본", value_column="측정값", row_key="가상체 가")["status"] == "located"
    assert compare_numeric_cell(table, subject_column="표본", value_column="측정값", row_key="가상체 가",
        expected_value="8")["reason"] == "unitless_cell_requires_typed_schema"


@pytest.mark.parametrize("control", ["\x00", "\x0b", "\u2028", "\u2029"])
def test_non_markdown_line_controls_are_not_interpreted_as_rows(control):
    assert compare(TABLE.replace("가상체 가", "가상체"+control+"가"))["reason"] == "unsupported_control_or_line_break"


def test_source_size_rows_and_decimal_digits_are_bounded():
    assert compare(TABLE+" "*20_000)["reason"] == "table_size_limit"
    large = "| 표본 | 측정값 |\n| --- | --- |\n" + "\n".join(f"| 대상{i} | 8 cm |" for i in range(101))
    assert compare(large)["status"] == "held"
    table = "| 표본 | 측정값 |\n| --- | --- |\n| 가상체 가 | " + "9"*51 + " |"
    assert compare_numeric_cell(table, subject_column="표본", value_column="측정값",
        row_key="가상체 가", expected_value="8")["reason"] == "scalar_digit_limit"
