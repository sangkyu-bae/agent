"""엑셀 시트 명세 정책 (excel-generator-spec-ops Design §3.2~§3.5).

LLM이 쓴 연산 명세(ops)·컬럼 의미 타입(column_types)의 허용 목록 검증과
셀 값 변환 규칙. ⚠️ 외부 의존(pandas·openpyxl·LangChain) 금지 — 순수 로직만.

excel-report-pivot-sources Design §3.1~§3.5: derive(계산 컬럼)·pivot(행→열) 검증,
pivot 뒤 열 이름 미정 상태(와일드카드) 추적, pivot 열 라벨·자연 정렬 규칙.
"""
import datetime
import re
from collections.abc import Callable
from typing import Any

from src.domain.excel_generator.expression_policy import compile_expression
from src.domain.excel_generator.multi_source_policy import (
    SourceContext,
    validate_join,
    validate_union,
)

# excel-multi-source-join Design §3.3·§3.4: union·join 은 다른 원천을 참조 — 별도 검증 경로
_SOURCE_VALIDATORS = {"union": validate_union, "join": validate_join}
ALLOWED_OPS = frozenset(
    {"select", "filter", "sort", "top", "groupby", "derive", "pivot"}
) | frozenset(_SOURCE_VALIDATORS)
ALLOWED_CMPS = frozenset({"==", "!=", ">", ">=", "<", "<=", "contains", "in"})
ALLOWED_AGG_FNS = frozenset({"sum", "mean", "count", "min", "max"})
SEMANTIC_TYPES = frozenset(
    {"text", "integer", "number", "currency", "percent", "date"}
)
# Design §3.3 — 의미 타입 → openpyxl number_format
NUMBER_FORMATS: dict[str, str] = {
    "text": "General",
    "integer": "#,##0",
    "number": "#,##0.00",
    "currency": "#,##0",
    "percent": "0.0%",
    "date": "yyyy-mm-dd",
}
# excel-number-format Design §3.1: "<타입>:<자릿수>" 표기를 허용하는 타입·자릿수 범위
DECIMAL_TYPES = frozenset({"number", "currency", "percent"})
MAX_DECIMALS = 6
MAX_OPS_PER_SHEET = 10
EXCEL_MAX_DATA_ROWS = 1_048_575  # 시트 최대 1,048,576행 - 헤더 1행

# Design §3.5: pivot 뒤 "열 이름 미정" 표식. 컬럼 목록에 있으면 없는 컬럼 검사를
# 건너뛴다 — 실제 존재 여부는 생성기 dry-run이 잡는다.
PIVOT_WILDCARD = "*"
# Design §3.2: 펼친 열 상한, 열 순서 방식, 빈 라벨 표기
MAX_PIVOT_COLUMNS = 100
PIVOT_ORDERS = frozenset({"natural", "source"})
PIVOT_BLANK_LABEL = "(빈값)"
# Design §3.4: 합계 행·열 — 합산 대상 의미 타입, 라벨 기본값·길이 상한
TOTAL_KEYS = frozenset({"row", "column"})
TOTAL_NUMERIC_TYPES = frozenset({"integer", "number", "currency"})
DEFAULT_TOTAL_LABEL = "합계"
MAX_TOTAL_LABEL_LEN = 30

_NUMERIC_RE = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)")
_DATE_RE = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})")
_CURRENCY_MARKS = ("₩", "$")


# ── ops 검증 (Design §3.2) ──────────────────────────────────────────────────
def validate_ops(
    ops: Any,
    columns: list[str],
    catalog_columns: list[list[str]] | None = None,
    self_idx: int | None = None,
) -> tuple[list[str], list[str]]:
    """(위반 사유 목록, 연산 후 결과 컬럼).

    컬럼 집합을 연산 순서대로 추적한다 — select로 빠진 컬럼은 이후 참조 불가,
    groupby 결과 컬럼(by + 집계 이름)은 이후 참조 가능.

    excel-multi-source-join Design §3.3: union 처럼 다른 원천을 참조하는 연산은
    catalog_columns(원천별 컬럼)·self_idx(현재 원천 번호)로 검증한다.
    """
    if not isinstance(ops, list):
        return ["ops는 배열이어야 합니다"], list(columns)
    if len(ops) > MAX_OPS_PER_SHEET:
        return [f"ops 수가 상한({MAX_OPS_PER_SHEET}개)을 초과했습니다"], list(columns)
    ctx = SourceContext(catalog_columns=catalog_columns, self_idx=self_idx)
    current = list(columns)
    violations: list[str] = []
    for i, op in enumerate(ops):
        source_validator = (
            _SOURCE_VALIDATORS.get(op.get("op")) if isinstance(op, dict) else None
        )
        if source_validator is not None:
            errors, current = source_validator(op, current, ctx, i)
        else:
            errors, current = _validate_one(op, current)
        violations.extend(f"ops[{i}] {e}" for e in errors)
    return violations, current


def agg_output_name(agg: dict) -> str:
    """집계 결과 컬럼명 — as 우선, 없으면 '{col}_{fn}'."""
    alias = agg.get("as")
    if isinstance(alias, str) and alias.strip():
        return alias.strip()
    return f"{agg.get('col')}_{agg.get('fn')}"


def _validate_one(op: Any, columns: list[str]) -> tuple[list[str], list[str]]:
    if not isinstance(op, dict):
        return ["연산은 객체여야 합니다"], columns
    validator = _VALIDATORS.get(op.get("op"))
    if validator is None:
        return [f"알 수 없는 연산: {op.get('op')!r}"], columns
    return validator(op, columns)


def _missing(names: list, columns: list[str]) -> list[str]:
    if PIVOT_WILDCARD in columns:  # Design §3.5 — 열 이름 미정
        return []
    return [f"없는 컬럼: {n!r}" for n in names if n not in columns]


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(
        isinstance(v, str) for v in value
    )


def _validate_select(op: dict, columns: list[str]) -> tuple[list[str], list[str]]:
    selected = op.get("columns")
    if not _is_str_list(selected):
        return ["select.columns는 1개 이상의 컬럼명 배열이어야 합니다"], columns
    errors = _missing(selected, columns)
    # Check M-4: 중복 열은 이후 참조 시 실행 오류
    if len(set(selected)) != len(selected):
        errors.append("select.columns에 중복 컬럼이 있습니다")
    return errors, (columns if errors else list(selected))


def _validate_filter(op: dict, columns: list[str]) -> tuple[list[str], list[str]]:
    errors = _missing([op.get("col")], columns)
    cmp, value = op.get("cmp"), op.get("value")
    if cmp not in ALLOWED_CMPS:
        errors.append(f"알 수 없는 비교 연산자: {cmp!r}")
    elif cmp == "in" and not isinstance(value, list):
        errors.append("in 비교의 value는 배열이어야 합니다")
    elif cmp == "contains" and not isinstance(value, str):
        errors.append("contains 비교의 value는 문자열이어야 합니다")
    elif cmp not in ("in", "contains") and (
        value is None or isinstance(value, (list, dict))
    ):
        # Check M-3: value 누락·null은 "None" 문자열 비교로 새지 않게 거부
        errors.append(f"{cmp} 비교의 value는 null이 아닌 단일 값이어야 합니다")
    return errors, columns


def _validate_sort(op: dict, columns: list[str]) -> tuple[list[str], list[str]]:
    keys = op.get("by")
    if not isinstance(keys, list) or not keys:
        return ["sort.by는 1개 이상의 정렬 키 배열이어야 합니다"], columns
    errors: list[str] = []
    for key in keys:
        if not isinstance(key, dict):
            errors.append("정렬 키는 {col, desc} 객체여야 합니다")
            continue
        errors.extend(_missing([key.get("col")], columns))
        if not isinstance(key.get("desc", False), bool):  # Check M-2
            errors.append("정렬 키의 desc는 true/false여야 합니다")
    return errors, columns


def _validate_top(op: dict, columns: list[str]) -> tuple[list[str], list[str]]:
    n = op.get("n")
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        return ["top.n은 1 이상의 정수여야 합니다"], columns
    return [], columns


def _validate_groupby(op: dict, columns: list[str]) -> tuple[list[str], list[str]]:
    keys, aggs = op.get("by"), op.get("agg")
    if not _is_str_list(keys):
        return ["groupby.by는 1개 이상의 컬럼명 배열이어야 합니다"], columns
    if not isinstance(aggs, list) or not aggs:
        return ["groupby.agg는 1개 이상의 집계 배열이어야 합니다"], columns
    errors = _missing(keys, columns)
    for agg in aggs:
        errors.extend(_validate_agg(agg, columns))
    if errors:
        return errors, columns
    names = [agg_output_name(a) for a in aggs]
    result = list(keys) + names
    if len(set(result)) != len(result):
        return ["groupby 결과 컬럼명이 중복됩니다"], columns
    return [], result


def _validate_agg(agg: Any, columns: list[str]) -> list[str]:
    if not isinstance(agg, dict):
        return ["집계는 {col, fn, as} 객체여야 합니다"]
    errors = _missing([agg.get("col")], columns)
    if agg.get("fn") not in ALLOWED_AGG_FNS:
        errors.append(f"알 수 없는 집계 함수: {agg.get('fn')!r}")
    return errors


def _validate_derive(op: dict, columns: list[str]) -> tuple[list[str], list[str]]:
    """Design §3.1 — as는 새 컬럼(덮어쓰기 금지), expr는 expression_policy가 검증."""
    alias = op.get("as")
    if not isinstance(alias, str) or not alias.strip():
        return ["derive.as는 비어 있지 않은 문자열이어야 합니다"], columns
    alias = alias.strip()
    wildcard = PIVOT_WILDCARD in columns
    errors, _ = compile_expression(op.get("expr"), columns, allow_unknown=wildcard)
    if alias in columns:
        errors.append(f"derive.as가 기존 컬럼과 중복됩니다: {alias!r}")
    return errors, (columns if errors else columns + [alias])


def _validate_pivot(op: dict, columns: list[str]) -> tuple[list[str], list[str]]:
    """Design §3.2 — 결과 컬럼은 index + 와일드카드(펼친 열 이름은 데이터에 달림)."""
    index, spread, values = op.get("index"), op.get("columns"), op.get("values")
    if not _is_str_list(index):
        return ["pivot.index는 1개 이상의 컬럼명 배열이어야 합니다"], columns
    if not isinstance(spread, str):
        return ["pivot.columns는 컬럼명 문자열 1개여야 합니다"], columns
    if not isinstance(values, str):
        return ["pivot.values는 컬럼명 문자열 1개여야 합니다"], columns
    errors = _missing(index + [spread, values], columns)
    if spread in index:
        errors.append("pivot.columns는 index에 포함될 수 없습니다")
    if values in index or values == spread:
        errors.append("pivot.values는 index·columns와 달라야 합니다")
    if op.get("fn", "sum") not in ALLOWED_AGG_FNS:
        errors.append(f"알 수 없는 집계 함수: {op.get('fn')!r}")
    if op.get("order", "natural") not in PIVOT_ORDERS:
        errors.append(
            f"pivot.order는 natural 또는 source여야 합니다: {op.get('order')!r}"
        )
    return errors, (columns if errors else list(index) + [PIVOT_WILDCARD])


_VALIDATORS: dict[str, Callable[[dict, list[str]], tuple[list[str], list[str]]]] = {
    "select": _validate_select,
    "filter": _validate_filter,
    "sort": _validate_sort,
    "top": _validate_top,
    "groupby": _validate_groupby,
    "derive": _validate_derive,
    "pivot": _validate_pivot,
}


# ── pivot 열 라벨·순서 (Design §3.2, 사용자 결정 Q4) ─────────────────────────
_DIGITS_RE = re.compile(r"(\d+)")


def pivot_label(value: Any) -> str:
    """펼친 열 라벨 문자열화 — 날짜는 시각 00:00이면 날짜만, 정수값 float는 정수."""
    if value is None:
        return PIVOT_BLANK_LABEL
    if isinstance(value, datetime.datetime):
        if value.time() == datetime.time(0, 0):
            return value.date().isoformat()
        return value.isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def sort_pivot_labels(labels: list, order: str) -> list:
    """원천 첫 등장 순서의 고유 라벨 → 열 순서. natural은 날짜 시간순 또는 자연 정렬.

    None(빈 라벨)은 항상 맨 끝. 같은 키는 입력 순서 유지(안정 정렬).
    """
    if order == "source":
        return list(labels)
    present = [v for v in labels if v is not None]
    blanks = [v for v in labels if v is None]
    dates = [_as_date(v) for v in present]
    if present and all(d is not None for d in dates):
        ordered = [v for _, v in sorted(zip(dates, present), key=lambda p: p[0])]
    else:
        ordered = sorted(present, key=_natural_key)
    return ordered + blanks


def _as_date(value: Any) -> datetime.datetime | None:
    if isinstance(value, (int, float)) or value is None:  # 숫자는 날짜로 보지 않음
        return None
    return parse_date_text(value)


def _natural_key(value: Any) -> tuple:
    """'1월' < '2월' < '10월' — 숫자 조각은 크기, 글자 조각은 글자 순."""
    parts = _DIGITS_RE.split(pivot_label(value))
    return tuple(
        (0, int(p), "") if p.isdigit() else (1, 0, p) for p in parts if p != ""
    )


# ── column_types 검증 (Design §3.3) ─────────────────────────────────────────
def validate_column_types(column_types: Any, columns: list[str]) -> list[str]:
    """허용 의미 타입·존재 컬럼만 통과."""
    if not isinstance(column_types, dict):
        return ["column_types는 {컬럼명: 타입} 객체여야 합니다"]
    # excel-report-pivot-sources Design §3.3: "*"는 나머지 컬럼 전체 — 존재 검사 제외
    named = [k for k in column_types if k != PIVOT_WILDCARD]
    errors = _missing(named, columns)
    errors.extend(
        f"알 수 없는 컬럼 타입: {t!r} "
        f"(자릿수는 number·currency·percent에만 0~{MAX_DECIMALS}, 예: \"number:1\")"
        for t in column_types.values()
        if parse_column_type(t) is None
    )
    return errors


def resolve_column_type(column: str, column_types: dict | None) -> str | None:
    """명시 타입 우선, 없으면 "*" 와일드카드 타입 (Design §3.3). 표기 그대로 반환."""
    if not column_types:
        return None
    if column in column_types:
        return column_types[column]
    return column_types.get(PIVOT_WILDCARD)


# ── 자릿수 표기 해석 (excel-number-format Design §3.1) ──────────────────────
def parse_column_type(spec: Any) -> tuple[str, int | None] | None:
    """"number:1" → ("number", 1), "number" → ("number", None), 잘못되면 None."""
    if not isinstance(spec, str):
        return None
    base, sep, digits = spec.partition(":")
    if base not in SEMANTIC_TYPES:
        return None
    if not sep:
        return base, None
    # Analysis G-2: isdigit()은 위첨자(²)도 참이라 int()가 실패 — ASCII 숫자만
    if base not in DECIMAL_TYPES or not (digits.isascii() and digits.isdecimal()):
        return None
    decimals = int(digits)
    return (base, decimals) if decimals <= MAX_DECIMALS else None


def base_column_type(column: str, column_types: dict | None) -> str | None:
    """값 변환·합계 대상 판정용 기본 타입. 미지정·잘못된 표기는 None."""
    parsed = parse_column_type(resolve_column_type(column, column_types))
    return parsed[0] if parsed else None


def number_format_for(column: str, column_types: dict | None) -> str:
    """셀 number_format. 자릿수가 없으면 NUMBER_FORMATS 그대로(무회귀)."""
    parsed = parse_column_type(resolve_column_type(column, column_types))
    if parsed is None:
        return "General"
    base, decimals = parsed
    if decimals is None:
        return NUMBER_FORMATS[base]
    fraction = "." + "0" * decimals if decimals else ""
    return f"0{fraction}%" if base == "percent" else f"#,##0{fraction}"


# ── totals 검증·대상 컬럼 (Design §3.4) ─────────────────────────────────────
def validate_totals(totals: Any) -> list[str]:
    """{"row": {label?}, "column": {label?}} — 둘 중 하나 이상."""
    if not isinstance(totals, dict):
        return ["totals는 객체여야 합니다"]
    if not totals:
        return ["totals에는 row 또는 column이 있어야 합니다"]
    errors = [f"알 수 없는 totals 키: {k!r}" for k in totals if k not in TOTAL_KEYS]
    for key in TOTAL_KEYS & set(totals):
        spec = totals[key]
        if not isinstance(spec, dict):
            errors.append(f"totals.{key}는 객체여야 합니다")
            continue
        errors.extend(_label_errors(key, spec))
    return errors


def _label_errors(key: str, spec: dict) -> list[str]:
    if "label" not in spec:
        return []
    label = spec["label"]
    if not isinstance(label, str) or not label.strip():
        return [f"totals.{key}.label은 비어 있지 않은 문자열이어야 합니다"]
    if len(label.strip()) > MAX_TOTAL_LABEL_LEN:
        return [f"totals.{key}.label은 {MAX_TOTAL_LABEL_LEN}자 이하여야 합니다"]
    return []


def total_label(totals: dict, key: str) -> str:
    spec = totals.get(key) or {}
    label = spec.get("label") if isinstance(spec, dict) else None
    if isinstance(label, str) and label.strip():
        return label.strip()
    return DEFAULT_TOTAL_LABEL


def resolve_total_columns(
    columns: list[str], rows: list[list], column_types: dict | None,
) -> list[int]:
    """합산 대상 컬럼 위치(0부터). 타입이 정해진 컬럼은 integer·number·currency만,
    타입이 없는 컬럼은 non-null 값이 1개 이상이고 전부 숫자(bool 제외)일 때."""
    picked: list[int] = []
    for pos, column in enumerate(columns):
        semantic = resolve_column_type(column, column_types)
        if semantic is not None:
            # excel-number-format §4.1: "number:1"도 number로 — 잘못된 표기는 비숫자
            numeric = base_column_type(column, column_types) in TOTAL_NUMERIC_TYPES
        else:
            numeric = _all_numbers([row[pos] for row in rows if pos < len(row)])
        if numeric:
            picked.append(pos)
    return picked


def _all_numbers(values: list) -> bool:
    present = [v for v in values if v is not None]
    return bool(present) and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in present
    )


# ── 셀 값 해석·변환 (Design §3.3, §6.3) ─────────────────────────────────────
def clean_numeric_text(value: Any) -> float | None:
    """숫자·숫자 문자열 → float. 천 단위 ','·통화 기호·접미 '원' 제거. 실패 시 None.

    claude-agent-e2e-fixes Design §4.3: 접미 '%'는 비율로 읽는다("8.9%" → 0.089).
    percent 서식(0.0%)·coerce_cell(percent)과 같은 기준이라 집계 결과가 서식과 맞는다.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return None if value != value else float(value)  # NaN 제외
    if not isinstance(value, str):
        return None
    text = value.strip().replace(",", "")
    for mark in _CURRENCY_MARKS:
        text = text.replace(mark, "")
    text = text.removesuffix("원").strip()
    is_percent = text.endswith("%")
    text = text.removesuffix("%").strip()
    if not _NUMERIC_RE.fullmatch(text):
        return None
    return float(text) / 100 if is_percent else float(text)


def parse_date_text(value: Any) -> datetime.datetime | None:
    """날짜 문자열·date·datetime → datetime. 실패 시 None."""
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, datetime.date):
        return datetime.datetime(value.year, value.month, value.day)
    if not isinstance(value, str):
        return None
    text = value.strip()
    match = _DATE_RE.fullmatch(text)
    try:
        if match:
            return datetime.datetime(*(int(g) for g in match.groups()))
        return datetime.datetime.fromisoformat(text)
    except ValueError:
        return None


def coerce_cell(value: Any, semantic_type: str) -> Any:
    """의미 타입에 맞춰 셀 값 변환. 빈 값은 None, 변환 실패는 원값."""
    converter = _CONVERTERS.get(semantic_type)
    if converter is None:  # text·알 수 없는 타입 — 그대로
        return value
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    converted = converter(value)
    return value if converted is None else converted


def _to_integer_like(value: Any) -> int | float | None:
    number = clean_numeric_text(value)
    if number is None:
        return None
    return int(number) if number.is_integer() else number


_CONVERTERS: dict[str, Callable[[Any], Any]] = {
    "integer": _to_integer_like,
    "currency": _to_integer_like,
    "number": clean_numeric_text,
    "percent": clean_numeric_text,  # % 접미는 clean_numeric_text가 비율로 처리
    "date": parse_date_text,
}
