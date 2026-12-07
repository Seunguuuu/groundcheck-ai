"""Conservative, source-local table lookup and scalar comparison candidate.

Not integrated into the verification graph. No models, network, fact dictionary,
unit conversion, arithmetic evaluation, inferred headers, or automatic completion.
All offsets are Python Unicode code-point offsets into the original input.
"""
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import re


MAX_SOURCE_CHARS = 20_000
MAX_ROWS = 100
MAX_COLUMNS = 12
_NUMBER = r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?"
_UNIT = r"[A-Za-z가-힣µμ°℃%]+(?:/[A-Za-z가-힣µμ°℃%]+)?"
_SCALAR = re.compile(rf"(?P<number>{_NUMBER})(?:\s*(?P<unit>{_UNIT}))?")
_SEPARATOR = re.compile(r":?-{3,}:?")


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Row:
    span: Span
    cells: tuple[Span, ...]


@dataclass(frozen=True)
class Table:
    source_sha256: str
    span: Span
    header: Row
    separator: Row
    rows: tuple[Row, ...]


class Held(ValueError):
    """A stable machine-readable reason, not a claim that a source is false."""


def _flags():
    return {"source_local_only": True, "world_truth_judgment": False,
            "nli_prediction": None, "automatic_completion_allowed": False,
            "candidate_version": "structured-table-scalar-v1"}


def _held(reason):
    return {"status": "held", "reason": reason, **_flags()}


def _row(source, text, offset):
    trimmed = text.strip()
    if not trimmed.startswith("|") or not trimmed.endswith("|"):
        raise Held("row_missing_outer_pipes")
    # Do not guess escaped pipes, merged cells, links, emphasis or HTML syntax.
    if re.search(r"[\\<>\[\]`]|\*\*|rowspan|colspan", trimmed, re.I):
        raise Held("unsupported_markup_or_merged_cell")
    pipes = [m.start() for m in re.finditer(r"\|", text)]
    cells = []
    for left, right in zip(pipes, pipes[1:]):
        raw = text[left + 1:right]
        if not raw.strip():
            raise Held("empty_cell")
        start = offset + left + 1 + len(raw) - len(raw.lstrip())
        end = offset + right - (len(raw) - len(raw.rstrip()))
        cells.append(Span(start, end, source[start:end]))
    return Row(Span(offset, offset + len(text), text), tuple(cells))


def parse_table(source):
    """Parse exactly one table, retaining source spans; raise Held on ambiguity."""
    if not isinstance(source, str) or not source.strip():
        raise Held("empty_or_nontext_source")
    if len(source) > MAX_SOURCE_CHARS:
        raise Held("table_size_limit")
    if any((ord(c)<32 and c not in '\r\n\t') or c in '\u2028\u2029' for c in source):
        raise Held("unsupported_control_or_line_break")
    records = []
    offset = 0
    for raw_line in source.splitlines(keepends=True):
        text = raw_line.rstrip("\r\n")
        records.append((text, offset))
        offset += len(raw_line)
    # Surrounding whitespace is allowed, but blanks inside a table are not.
    while records and not records[0][0].strip():
        records.pop(0)
    while records and not records[-1][0].strip():
        records.pop()
    if not 3 <= len(records) <= MAX_ROWS + 2:
        raise Held("missing_header_separator_data_or_row_limit")
    if any(not text.strip() for text, _ in records):
        raise Held("internal_blank_or_multiple_tables")
    parsed = tuple(_row(source, text, offset) for text, offset in records)
    width = len(parsed[0].cells)
    if not 2 <= width <= MAX_COLUMNS or any(len(row.cells) != width for row in parsed):
        raise Held("nonrectangular_or_column_limit")
    if not all(_SEPARATOR.fullmatch(cell.text) for cell in parsed[1].cells):
        raise Held("missing_or_invalid_separator")
    headers = [cell.text for cell in parsed[0].cells]
    if not all(re.search(r"[가-힣A-Za-z]", h) for h in headers):
        raise Held("unlabeled_or_numeric_header")
    if len({h.casefold() for h in headers}) != width:
        raise Held("duplicate_headers")
    start, end = parsed[0].span.start, parsed[-1].span.end
    return Table(hashlib.sha256(source.encode("utf-8")).hexdigest(),
                 Span(start, end, source[start:end]), parsed[0], parsed[1], parsed[2:])


def lookup_cell(source, *, subject_column, value_column, row_key):
    """Locate one cell using explicit exact headers/key. Never infer a schema."""
    args = (subject_column, value_column, row_key)
    if any(not isinstance(v, str) or not v or v != v.strip() for v in args):
        return _held("lookup_arguments_must_be_exact_nonempty_text")
    if subject_column == value_column:
        return _held("subject_and_value_column_must_differ")
    try:
        table = parse_table(source)
        headers = [cell.text for cell in table.header.cells]
        if subject_column not in headers or value_column not in headers:
            raise Held("explicit_header_not_found")
        subject_index, value_index = headers.index(subject_column), headers.index(value_column)
        matched = [row for row in table.rows if row.cells[subject_index].text == row_key]
        if not matched:
            raise Held("exact_row_key_not_found")
        if len(matched) != 1:
            raise Held("duplicate_row_key")
        row = matched[0]
        return {"status": "located", "reason": "unique_exact_header_and_row_key",
                "source_sha256": table.source_sha256,
                "evidence": {"table": asdict(table.span), "header_row": asdict(table.header.span),
                    "separator_row": asdict(table.separator.span), "data_row": asdict(row.span),
                    "subject_header": asdict(table.header.cells[subject_index]),
                    "value_header": asdict(table.header.cells[value_index]),
                    "subject_cell": asdict(row.cells[subject_index]),
                    "value_cell": asdict(row.cells[value_index])}, **_flags()}
    except Held as error:
        return _held(str(error))


def _scalar(value):
    if not isinstance(value, str) or len(value) > 80 or value != value.strip():
        raise Held("scalar_must_be_short_exact_text")
    # Bound/approximation markers can be attached directly to a Korean unit.
    # Treat them as unresolved scope, not as part of an invented literal unit.
    if re.search(r"이상|이하|미만|초과|내외|정도|가량|쯤|부터|까지|최소|최대|씩|당|(?<=\d)여", value):
        raise Held("unsupported_scalar_range_exponent_or_annotation")
    match = _SCALAR.fullmatch(value)
    if not match:
        raise Held("unsupported_scalar_range_exponent_or_annotation")
    # Lower-case e is also a potential unit, so reject all exponent-looking forms.
    if re.search(r"[eE][+-]?[0-9]|[×^~≈≤≥]|\b(?:NaN|Inf)\b", value):
        raise Held("unsupported_scalar_range_exponent_or_annotation")
    number = match["number"]
    if sum(char.isdigit() for char in number) > 50:
        raise Held("scalar_digit_limit")
    try:
        decimal = Decimal(number)
    except InvalidOperation:
        raise Held("invalid_decimal") from None
    return decimal, match["unit"] or ""


def compare_numeric_cell(source, *, subject_column, value_column, row_key, expected_value):
    """Compare exact Decimal values with identical literal inline units only.

    `supported_cell` means the caller's scalar matches this source cell. It does
    not prove world truth, source reliability, question relevance, or NLI output.
    A different scalar with identical units is `mismatch`, not logical refutation.
    """
    located = lookup_cell(source, subject_column=subject_column,
                          value_column=value_column, row_key=row_key)
    if located["status"] == "held":
        return located
    try:
        # A header may declare a unit or scope. Do not infer its relationship to
        # bare numeric cells without an independently validated typed schema.
        if re.search(r"[()\[\]/%℃°]|\b(?:unit|units)\b|단위", value_column, re.I):
            raise Held("header_unit_or_scope_not_resolved")
        observed_text = located["evidence"]["value_cell"]["text"]
        observed, unit = _scalar(observed_text)
        expected, expected_unit = _scalar(expected_value)
        if unit != expected_unit:
            raise Held("unit_mismatch_no_conversion")
        if not unit:
            # A bare 8 may inherit cm, %, counts or scope from surrounding prose.
            # Until a typed schema is independently validated, merely equal bare
            # numbers can be located but must not receive a support-like status.
            raise Held("unitless_cell_requires_typed_schema")
        return {**located, "status": "supported_cell" if observed == expected else "mismatch",
                "reason": "exact_decimal_and_literal_unit_comparison",
                "observed": observed_text, "expected": expected_value,
                "literal_unit": unit, "numeric_normalization": "Decimal; no rounding or conversion"}
    except Held as error:
        return {**located, "status": "held", "reason": str(error)}
