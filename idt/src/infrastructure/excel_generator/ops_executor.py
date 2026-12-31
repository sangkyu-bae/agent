"""원천 연산 명세(ops) 실행기 (excel-generator-spec-ops Design §3.2, §6.3).

domain 정책(validate_ops)을 통과한 명세만 받는다는 전제로 pandas로 실행한다.
숫자·날짜 해석은 비교·정렬·집계 판단에만 쓰고, 결과 셀은 원천 값 그대로 둔다.
문자열 평가(DataFrame.query/eval)는 쓰지 않는다 (Design §7).

excel-report-pivot-sources Design §3.1·§3.2: derive(계산 컬럼)·pivot(행→열).
excel-multi-source-join Design §3.3: union(다른 원천 이어 붙이기) — run_ops 의 lookup 사용.
정적 검증이 와일드카드로 건너뛴 컬럼 존재·이름 충돌은 여기서 ValueError로 드러나고,
생성기 dry-run이 그것을 재시도 사유로 쓴다.
"""
import operator
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from src.domain.excel_generator.join_key_policy import (
    JOIN_MAX_ROW_RATIO,
    join_row_limit,
    normalize_key_tuple,
)
from src.domain.excel_generator.multi_source_policy import (
    join_brought_columns,
    join_keys,
    join_result_columns,
    parse_raw_index,
    union_columns,
)
from src.domain.excel_generator.expression_policy import (
    compile_expression,
    evaluate_expression,
    referenced_columns,
)
from src.domain.excel_generator.spec_policies import (
    EXCEL_MAX_DATA_ROWS,
    MAX_PIVOT_COLUMNS,
    agg_output_name,
    clean_numeric_text,
    parse_date_text,
    pivot_label,
    sort_pivot_labels,
)

_COMPARATORS: dict[str, Callable[[Any, Any], bool]] = {
    "==": operator.eq, "!=": operator.ne,
    ">": operator.gt, ">=": operator.ge,
    "<": operator.lt, "<=": operator.le,
}


# excel-multi-source-join Design §3.3: 원천 번호 → (컬럼, 행, 표시 라벨)
SourceLookup = Callable[[int], tuple[list[str], list[list], str]]


class OpRejectedError(ValueError):
    """상한 초과처럼 계획이 아니라 데이터·정책 때문에 실행하지 않은 연산.

    excel-join-reject-surface §3.1: str(e) 는 재요청용 원문, reason 은 답변용
    (지시문 없음), ref 는 reason 안의 원천 참조("raw:0", 없으면 "").
    """

    def __init__(self, message: str, *, reason: str, ref: str = "") -> None:
        super().__init__(message)
        self.reason = reason
        self.ref = ref


@dataclass(frozen=True)
class OpsOutcome:
    """run_ops 결과 — notes 는 사용자에게 알릴 실행 메모(Design §3.7)."""

    columns: list[str]
    rows: list[list]
    truncated: bool
    notes: tuple[str, ...] = ()


@dataclass
class _OpsContext:
    lookup: SourceLookup | None
    source_label: str
    join_max_row_ratio: int = JOIN_MAX_ROW_RATIO
    notes: list[str] = field(default_factory=list)


def apply_ops(
    columns: list[str], rows: list[list], ops: list[dict],
) -> tuple[list[str], list[list], bool]:
    """(결과 컬럼, 결과 행, Excel 행 한도 절단 여부) — 원천 1개 연산 전용 호환 진입점.

    Plan SC-1: 결과 행에는 llm 시트 300행 상한을 적용하지 않는다.
    """
    outcome = run_ops(columns, rows, ops)
    return outcome.columns, outcome.rows, outcome.truncated


def run_ops(
    columns: list[str],
    rows: list[list],
    ops: list[dict],
    *,
    lookup: SourceLookup | None = None,
    source_label: str = "",
    join_max_row_ratio: int = JOIN_MAX_ROW_RATIO,
) -> OpsOutcome:
    """ops 실행. union·join 처럼 다른 원천을 쓰는 연산은 lookup 으로 원천을 조회한다."""
    # pandas 3.0 문자열 dtype 추론을 막아 원천 값(int·str·None)을 그대로 보존
    df = pd.DataFrame(rows, columns=columns, dtype=object)
    ctx = _OpsContext(
        lookup=lookup, source_label=source_label,
        join_max_row_ratio=join_max_row_ratio,
    )
    for op in ops:
        df = _apply_one(df, op, ctx).reset_index(drop=True)
    out_rows = [
        [_native(v) for v in row]
        for row in df.itertuples(index=False, name=None)
    ]
    truncated = len(out_rows) > EXCEL_MAX_DATA_ROWS
    if truncated:
        out_rows = out_rows[:EXCEL_MAX_DATA_ROWS]
    return OpsOutcome(
        columns=[str(c) for c in df.columns], rows=out_rows,
        truncated=truncated, notes=tuple(ctx.notes),
    )


def _apply_one(df: pd.DataFrame, op: dict, ctx: _OpsContext) -> pd.DataFrame:
    name = op.get("op")
    source_handler = _SOURCE_HANDLERS.get(name)
    if source_handler is not None:
        return source_handler(df, op, ctx)
    handler = _HANDLERS.get(name)
    if handler is None:
        raise ValueError(f"알 수 없는 연산: {name!r}")
    return handler(df, op)


# ── 공용 값 처리 ─────────────────────────────────────────────────────────────
def _is_null(value: Any) -> bool:
    if value is None or value is pd.NaT:
        return True
    return isinstance(value, float) and value != value


def _native(value: Any) -> Any:
    """NaN·NaT → None, numpy 스칼라 → 파이썬 기본형 (exporter·JSON 안전)."""
    if _is_null(value):
        return None
    item = getattr(value, "item", None)
    return item() if callable(item) and not isinstance(value, pd.Timestamp) else value


def _text(value: Any) -> str:
    return str(value)


# ── select / top ────────────────────────────────────────────────────────────
def _apply_select(df: pd.DataFrame, op: dict) -> pd.DataFrame:
    return df[list(op["columns"])]


def _apply_top(df: pd.DataFrame, op: dict) -> pd.DataFrame:
    return df.head(int(op["n"]))


# ── filter (Design §6.3) ────────────────────────────────────────────────────
def _apply_filter(df: pd.DataFrame, op: dict) -> pd.DataFrame:
    series = df[op["col"]]
    cmp, value = op["cmp"], op.get("value")
    if cmp == "in":
        mask = _in_mask(series, value)
    elif cmp == "contains":
        mask = [not _is_null(v) and value in _text(v) for v in series]
    else:
        mask = _compare_mask(series, cmp, value)
    return df[pd.Series(mask, index=df.index, dtype=bool)]


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _in_mask(series: pd.Series, values: list) -> list[bool]:
    """문자열 일치 또는 숫자 값 일치 (Check I-1: float 셀 5.0 ∈ [5]).

    숫자 일치는 value 원소가 실제 숫자일 때만 — 문자열 "001"은 글자 그대로 비교해
    앞자리 0 코드를 지킨다 (Check M-1).
    """
    texts = {_text(v) for v in values}
    numbers = {float(v) for v in values if _is_number(v)}
    mask = []
    for cell in series:
        if _is_null(cell):
            mask.append(False)
            continue
        number = clean_numeric_text(cell) if numbers else None
        mask.append(_text(cell) in texts or number in numbers)
    return mask


def _compare_mask(series: pd.Series, cmp: str, value: Any) -> list[bool]:
    """해석 방식(숫자·날짜·문자열)을 정해 비교 (Design §6.3).

    해석 불가 셀은 비교에서 제외(False)하되, '!='는 포함(True)한다.
    """
    convert, target = _comparison_mode(cmp, value)
    compare = _COMPARATORS[cmp]
    mask = []
    for cell in series:
        converted = None if _is_null(cell) else convert(cell)
        mask.append(cmp == "!=" if converted is None else compare(converted, target))
    return mask


def _comparison_mode(cmp: str, value: Any) -> tuple[Callable[[Any], Any], Any]:
    """'=='·'!='는 value가 실제 숫자일 때만 숫자 비교 (문자열은 글자 그대로, M-1).

    크기 비교는 숫자 문자열·날짜 문자열도 해석한다 — "999" > "1000" 같은
    글자 순서 비교는 거의 항상 의도와 다르다.
    """
    if cmp in ("==", "!="):
        if _is_number(value):
            return clean_numeric_text, float(value)
        return _text, _text(value)
    number = clean_numeric_text(value)
    if number is not None:
        return clean_numeric_text, number
    date = parse_date_text(value)
    if date is not None:
        return parse_date_text, date
    return _text, _text(value)


# ── sort (Design §6.3) ──────────────────────────────────────────────────────
def _apply_sort(df: pd.DataFrame, op: dict) -> pd.DataFrame:
    keys = op["by"]
    return df.sort_values(
        by=[k["col"] for k in keys],
        ascending=[not k.get("desc", False) for k in keys],
        key=_sort_key,
        na_position="last",
        kind="mergesort",
    )


def _sort_key(series: pd.Series) -> pd.Series:
    """non-null 값이 전부 숫자로 해석되면 숫자 정렬, 아니면 문자열 정렬."""
    values = [None if _is_null(v) else v for v in series]
    numbers = [None if v is None else clean_numeric_text(v) for v in values]
    all_numeric = all(n is not None for v, n in zip(values, numbers) if v is not None)
    if all_numeric:
        return pd.Series(numbers, index=series.index, dtype="float64")
    texts = [None if v is None else _text(v) for v in values]
    return pd.Series(texts, index=series.index, dtype=object)


# ── groupby (Design §3.2, §6.3) ─────────────────────────────────────────────
def _apply_groupby(df: pd.DataFrame, op: dict) -> pd.DataFrame:
    keys = list(op["by"])
    work = df[keys].copy()
    spec: dict[str, Any] = {}
    for agg in op["agg"]:
        name = agg_output_name(agg)
        source = df[agg["col"]]
        if agg["fn"] == "count":  # non-null 개수 (해석 불가 값도 값으로 셈)
            work[name] = [0 if _is_null(v) else 1 for v in source]
            spec[name] = "sum"
        else:
            work[name] = pd.Series(
                [None if _is_null(v) else clean_numeric_text(v) for v in source],
                index=df.index, dtype="float64",
            )
            spec[name] = _AGG_FUNCS[agg["fn"]]
    grouped = work.groupby(keys, dropna=False, sort=False).agg(spec)
    return grouped.reset_index()


def _sum_or_none(series: pd.Series) -> float:
    # 숫자 값이 하나도 없는 그룹은 0이 아니라 빈 값 (데이터 없음 ≠ 0)
    return series.sum(min_count=1)


_AGG_FUNCS: dict[str, Any] = {
    "sum": _sum_or_none, "mean": "mean", "min": "min", "max": "max",
}

# ── derive (Design §3.1) ────────────────────────────────────────────────────
def _numeric_or_none(value: Any) -> float | None:
    return None if _is_null(value) else clean_numeric_text(value)


def _apply_derive(df: pd.DataFrame, op: dict) -> pd.DataFrame:
    alias = str(op["as"]).strip()
    columns = [str(c) for c in df.columns]
    if alias in columns:
        raise ValueError(f"derive.as가 기존 컬럼과 중복됩니다: {alias!r}")
    errors, rpn = compile_expression(op["expr"], columns)
    if errors:
        raise ValueError("; ".join(errors))
    refs = referenced_columns(rpn)
    records = df[refs].to_dict("records") if refs else [{}] * len(df)
    values = [
        evaluate_expression(rpn, {c: _numeric_or_none(row[c]) for c in refs})
        for row in records
    ]
    out = df.copy()
    out[alias] = pd.Series(values, index=df.index, dtype=object)
    return out


# ── pivot (Design §3.2) ─────────────────────────────────────────────────────
def _apply_pivot(df: pd.DataFrame, op: dict) -> pd.DataFrame:
    index = list(op["index"])
    labels = _pivot_columns(df[op["columns"]], op.get("order", "natural"), index)
    cells: dict[tuple, dict[str, list]] = {}
    for key, label, value in zip(
        _index_keys(df, index),
        (pivot_label(_native(v)) for v in df[op["columns"]]),
        df[op["values"]],
    ):
        cells.setdefault(key, {}).setdefault(label, []).append(value)
    fn = op.get("fn", "sum")
    rows = [
        list(key) + [_pivot_agg(by_label.get(label), fn) for label in labels]
        for key, by_label in cells.items()
    ]
    return pd.DataFrame(rows, columns=index + labels, dtype=object)


def _pivot_columns(series: pd.Series, order: str, index: list[str]) -> list[str]:
    """펼친 열 라벨 — 원천 첫 등장 고유값을 정렬해 문자열화. 상한·충돌 검사."""
    first_raw: dict[str, Any] = {}
    for raw in series:
        value = _native(raw)
        first_raw.setdefault(pivot_label(value), value)
    ordered = sort_pivot_labels(list(first_raw.values()), order)
    labels = [pivot_label(v) for v in ordered]
    if len(labels) > MAX_PIVOT_COLUMNS:
        raise OpRejectedError(
            f"pivot 펼친 열이 상한({MAX_PIVOT_COLUMNS}개)을 넘습니다: {len(labels)}개",
            reason=(
                f"펼친 열이 {len(labels)}개로 상한 {MAX_PIVOT_COLUMNS}개를 넘습니다"
            ),
        )
    clash = sorted(set(labels) & set(index))
    if clash:
        raise ValueError(f"pivot 열 라벨이 index 컬럼과 충돌합니다: {clash}")
    return labels


def _index_keys(df: pd.DataFrame, index: list[str]) -> list[tuple]:
    return [
        tuple(_native(v) for v in row)
        for row in df[index].itertuples(index=False, name=None)
    ]


def _pivot_agg(values: list | None, fn: str) -> int | float | None:
    """빈 조합은 None(데이터 없음 ≠ 0). count는 non-null 개수."""
    if values is None:
        return None
    if fn == "count":
        return sum(0 if _is_null(v) else 1 for v in values)
    numbers = [n for n in (_numeric_or_none(v) for v in values) if n is not None]
    if not numbers:
        return None
    result = _PIVOT_AGGS[fn](numbers)
    return int(result) if float(result).is_integer() else result


_PIVOT_AGGS: dict[str, Callable[[list[float]], float]] = {
    "sum": sum,
    "mean": lambda xs: sum(xs) / len(xs),
    "min": min,
    "max": max,
}

# ── union (excel-multi-source-join Design §3.3) ─────────────────────────────
def _apply_union(df: pd.DataFrame, op: dict, ctx: _OpsContext) -> pd.DataFrame:
    """현재 표 뒤에 다른 원천을 이어 붙인다 — 컬럼은 이름 합집합, 없는 값은 None.

    pandas.concat 대신 직접 맞춘다: NaN 채움·dtype 승격 없이 원천 값을 그대로 둔다.
    """
    if ctx.lookup is None:
        raise ValueError("union은 다른 원천 조회(lookup) 없이 실행할 수 없습니다")
    parts = [([str(c) for c in df.columns], _df_rows(df), ctx.source_label)]
    for ref in op.get("sources") or []:
        idx = parse_raw_index(ref)
        if idx is None:
            raise ValueError(f"알 수 없는 원천 참조: {ref!r}")
        parts.append(ctx.lookup(idx))
    merged = union_columns([cols for cols, _, _ in parts])
    labels = op.get("labels") or [label for _, _, label in parts]
    out_rows: list[list] = []
    for (cols, rows, _), label in zip(parts, labels):
        out_rows.extend(_align_rows(cols, rows, merged, label, op))
    label_column = op.get("label_column")
    out_cols = ([label_column.strip()] if label_column else []) + merged
    return pd.DataFrame(out_rows, columns=out_cols, dtype=object)


def _df_rows(df: pd.DataFrame) -> list[list]:
    return [list(row) for row in df.itertuples(index=False, name=None)]


def _align_rows(
    cols: list[str], rows: list[list], merged: list[str], label: str, op: dict,
) -> list[list]:
    """원천 행을 합집합 컬럼 순서로 재배치 (label_column 이 있으면 맨 앞에 라벨)."""
    pos = {str(c).strip(): i for i, c in enumerate(cols)}
    prefix = [label] if op.get("label_column") else []
    return [
        prefix + [row[pos[c]] if c in pos else None for c in merged]
        for row in rows
    ]


# ── join (excel-multi-source-join Design §3.4~§3.7) ─────────────────────────
def _apply_join(df: pd.DataFrame, op: dict, ctx: _OpsContext) -> pd.DataFrame:
    """다른 원천의 컬럼을 정규화한 키로 붙인다(left|inner).

    문자열 평가·pandas.merge 대신 dict 매칭 — 키 정규화("001"=1)와 실행 전 행 상한을
    같은 색인으로 처리하고, 원천 값은 dtype 승격 없이 그대로 둔다.
    """
    if ctx.lookup is None:
        raise ValueError("join은 다른 원천 조회(lookup) 없이 실행할 수 없습니다")
    ref = op.get("source")
    idx = parse_raw_index(ref)
    if idx is None:
        raise ValueError(f"알 수 없는 원천 참조: {ref!r}")
    right_cols, right_rows, label = ctx.lookup(idx)
    left_keys, right_keys = join_keys(op)
    brought = join_brought_columns(op, right_cols)
    index = _right_index(right_cols, right_rows, right_keys, brought)
    left_cols = [str(c) for c in df.columns]
    left_rows = _df_rows(df)
    left_tuples = _left_key_tuples(left_cols, left_rows, left_keys)
    how = op.get("how", "left")
    _check_join_limit(left_tuples, index, how, ctx.join_max_row_ratio, ref, left_keys)
    rows, unmatched = _join_rows(left_rows, left_tuples, index, how, len(brought))
    ctx.notes.extend(_join_notes(len(left_rows), unmatched, how, label, left_keys))
    return pd.DataFrame(
        rows, columns=join_result_columns(left_cols, brought), dtype=object,
    )


def _right_index(
    cols: list[str], rows: list[list], keys: list[str], brought: list[str],
) -> dict[tuple, list[list]]:
    """정규화 키 → 가져올 값 목록들. 빈 키 행은 색인하지 않는다(Design §3.5)."""
    pos = {c: i for i, c in enumerate(cols)}
    index: dict[tuple, list[list]] = {}
    for row in rows:
        key = normalize_key_tuple([row[pos[k]] for k in keys])
        if key is not None:
            index.setdefault(key, []).append([row[pos[c]] for c in brought])
    return index


def _left_key_tuples(
    cols: list[str], rows: list[list], keys: list[str],
) -> list[tuple | None]:
    pos = {c: i for i, c in enumerate(cols)}
    return [
        normalize_key_tuple([_native(row[pos[k]]) for k in keys]) for row in rows
    ]


def _check_join_limit(
    left_tuples: list, index: dict, how: str, ratio: int, ref, keys: list[str],
) -> None:
    """Design §3.6: 행을 만들기 전에 결과 행 수를 세어 상한 초과면 거부(사용자 결정)."""
    keep_unmatched = 1 if how == "left" else 0
    expected = sum(len(index.get(k, ())) or keep_unmatched for k in left_tuples)
    limit = join_row_limit(len(left_tuples), ratio)
    if expected <= limit:
        return
    top_key, top_rows = max(index.items(), key=lambda kv: len(kv[1]))
    top = f"최다 '{'/'.join(top_key)}' {len(top_rows)}건"
    raise OpRejectedError(
        f"join 결과가 {expected}행으로 상한 {limit}행을 넘습니다 — 원천 {ref}의 키 "
        f"{keys}가 중복됩니다({top}). "
        "키를 더 지정하거나 연결 없이 시트를 나누세요",
        reason=(
            f"연결 결과가 {expected}행으로 상한 {limit}행을 넘습니다 — {ref}의 키 "
            f"{', '.join(keys)}가 중복됩니다({top}). 이 상한은 요청으로 늘릴 수 "
            f"없습니다. 연결하려면 {ref}에서 같은 키가 한 행만 남도록 줄여야 합니다"
        ),
        ref=str(ref),
    )


def _join_rows(
    left_rows: list[list], left_tuples: list, index: dict, how: str, width: int,
) -> tuple[list[list], int]:
    """(결과 행, 짝 없는 왼쪽 행 수)."""
    out: list[list] = []
    unmatched = 0
    for row, key in zip(left_rows, left_tuples):
        matches = index.get(key) if key is not None else None
        if matches:
            out.extend(list(row) + values for values in matches)
            continue
        unmatched += 1
        if how == "left":
            out.append(list(row) + [None] * width)
    return out, unmatched


def _join_notes(
    left_count: int, unmatched: int, how: str, label: str, keys: list[str],
) -> list[str]:
    """Design §3.7: 사용자에게 알릴 연결 결과 메모."""
    if left_count and unmatched == left_count:
        return [f"⚠️ '{label}' 연결 — 키 {keys}로 연결된 행이 없습니다. 키 형식을 확인하세요"]
    if not unmatched:
        return []
    if how == "inner":
        return [f"'{label}' 연결 — 짝이 없는 {unmatched}행이 빠졌습니다"]
    return [
        f"'{label}' 연결 — 왼쪽 {left_count}행 중 {unmatched}행은 짝이 없어 "
        "가져온 컬럼이 비어 있습니다"
    ]


_SOURCE_HANDLERS: dict[
    str, Callable[[pd.DataFrame, dict, _OpsContext], pd.DataFrame]
] = {
    "union": _apply_union,
    "join": _apply_join,
}


_HANDLERS: dict[str, Callable[[pd.DataFrame, dict], pd.DataFrame]] = {
    "select": _apply_select,
    "filter": _apply_filter,
    "sort": _apply_sort,
    "top": _apply_top,
    "groupby": _apply_groupby,
    "derive": _apply_derive,
    "pivot": _apply_pivot,
}
