"""여러 원천을 참조하는 연산(union·join) 검증 정책 (excel-multi-source-join Design §3.3·§3.4).

일반 ops 와 달리 다른 원천을 "raw:<번호>"로 참조하므로, 원천별 컬럼 목록(catalog_columns)과
현재 시트의 원천 번호(self_idx)를 함께 받는다.
⚠️ 외부 의존(pandas·openpyxl·LangChain) 금지 — 순수 로직만.
"""
from dataclasses import dataclass
from typing import Any

_RAW_PREFIX = "raw:"
# Design §3.3: 현재 원천 + 최대 9개 = 결과 시트 하나에 원천 10개
MAX_UNION_SOURCES = 9
# Design §3.4: join 키 개수 상한, 허용 방식
MAX_JOIN_KEYS = 3
JOIN_HOWS = frozenset({"left", "inner"})
# 정적 검증이 이름을 모르는 pivot 열 표식 (spec_policies.PIVOT_WILDCARD 와 같은 값)
_WILDCARD = "*"


@dataclass(frozen=True)
class SourceContext:
    """검증 시 다른 원천 참조에 필요한 정보."""

    catalog_columns: list[list[str]] | None
    self_idx: int | None


def parse_raw_index(source: str) -> int | None:
    """'raw:<idx>' → idx. raw 형식이 아니거나 숫자가 아니면 None."""
    if not isinstance(source, str) or not source.startswith(_RAW_PREFIX):
        return None
    try:
        return int(source[len(_RAW_PREFIX):])
    except ValueError:
        return None


def union_columns(column_lists: list[list[str]]) -> list[str]:
    """원천 순서대로 컬럼 합집합 — 이름은 앞뒤 공백만 제거해 비교(Design §3.3)."""
    out: list[str] = []
    for columns in column_lists:
        for name in columns:
            key = str(name).strip()
            if key not in out:
                out.append(key)
    return out


def validate_union(
    op: dict, columns: list[str], ctx: SourceContext, position: int,
) -> tuple[list[str], list[str]]:
    """(위반 사유, union 결과 컬럼). 위반이 있으면 입력 컬럼을 그대로 돌려준다."""
    if ctx.catalog_columns is None:
        return ["원천 카탈로그 없이 union을 검증할 수 없습니다"], columns
    errors = [] if position == 0 else ["union은 ops의 첫 연산이어야 합니다"]
    indexes, ref_errors = _source_indexes(op.get("sources"), ctx)
    errors.extend(ref_errors)
    if ref_errors:
        return errors, columns
    merged = union_columns([columns] + [ctx.catalog_columns[i] for i in indexes])
    label_errors, result = _apply_label(op, merged, len(indexes) + 1)
    errors.extend(label_errors)
    return errors, (columns if errors else result)


def _source_indexes(
    sources: Any, ctx: SourceContext,
) -> tuple[list[int], list[str]]:
    if not isinstance(sources, list) or not sources:
        return [], ["union.sources는 1개 이상의 \"raw:<번호>\" 배열이어야 합니다"]
    if len(sources) > MAX_UNION_SOURCES:
        return [], [f"union.sources는 최대 {MAX_UNION_SOURCES}개입니다"]
    errors: list[str] = []
    indexes: list[int] = []
    for ref in sources:
        idx, error = _check_ref(ref, ctx, indexes)
        if error:
            errors.append(error)
        else:
            indexes.append(idx)
    return indexes, errors


def _check_ref(
    ref: Any, ctx: SourceContext, seen: list[int],
) -> tuple[int, str]:
    idx = parse_raw_index(ref)
    size = len(ctx.catalog_columns or [])
    if idx is None:
        return -1, f"알 수 없는 원천 참조: {ref!r}"
    if not 0 <= idx < size:
        return -1, f"원천 범위 초과: {ref!r} (카탈로그 {size}개)"
    if idx == ctx.self_idx:
        return -1, f"자기 자신은 참조할 수 없습니다: {ref!r}"
    if idx in seen:
        return -1, f"중복 원천 참조: {ref!r}"
    return idx, ""


def _apply_label(
    op: dict, merged: list[str], source_count: int,
) -> tuple[list[str], list[str]]:
    label_column, labels = op.get("label_column"), op.get("labels")
    if label_column is None:
        if labels is not None:
            return ["union.labels는 label_column과 함께 써야 합니다"], merged
        return [], merged
    if not isinstance(label_column, str) or not label_column.strip():
        return ["union.label_column은 비어 있지 않은 문자열이어야 합니다"], merged
    if label_column.strip() in merged:
        return [f"union.label_column이 기존 컬럼과 겹칩니다: {label_column!r}"], merged
    if labels is not None and not _labels_ok(labels, source_count):
        return [
            f"union.labels는 문자열 {source_count}개(현재 원천 포함) 배열이어야 합니다"
        ], merged
    return [], [label_column.strip()] + merged


def _labels_ok(labels: Any, count: int) -> bool:
    return (
        isinstance(labels, list) and len(labels) == count
        and all(isinstance(v, str) for v in labels)
    )


# ── join (Design §3.4) ──────────────────────────────────────────────────────
def join_result_columns(left: list[str], brought: list[str]) -> list[str]:
    """왼쪽 컬럼 + 가져온 컬럼. 이름이 겹치면 _2, _3 … 을 붙인다(검증·실행 공용)."""
    out = list(left)
    for name in brought:
        candidate, n = name, 2
        while candidate in out:
            candidate = f"{name}_{n}"
            n += 1
        out.append(candidate)
    return out


def join_keys(op: dict) -> tuple[list[str], list[str]]:
    """(왼쪽 키, 오른쪽 키) — on 이면 양쪽 같은 이름. 검증을 통과한 명세 전제."""
    if op.get("on") is not None:
        return list(op["on"]), list(op["on"])
    return list(op.get("left_on") or []), list(op.get("right_on") or [])


def join_brought_columns(op: dict, right_columns: list[str]) -> list[str]:
    """오른쪽에서 가져올 컬럼 — columns 가 없으면 오른쪽 키를 뺀 전부."""
    if op.get("columns") is not None:
        return list(op["columns"])
    _, right_keys = join_keys(op)
    return [c for c in right_columns if c not in right_keys]


def validate_join(
    op: dict, columns: list[str], ctx: SourceContext, position: int,
) -> tuple[list[str], list[str]]:
    """(위반 사유, join 결과 컬럼). position 은 union 과 같은 시그니처용(제약 없음)."""
    del position
    if ctx.catalog_columns is None:
        return ["원천 카탈로그 없이 join을 검증할 수 없습니다"], columns
    idx, ref_error = _check_ref(op.get("source"), ctx, [])
    if ref_error:
        return [ref_error], columns
    right = list(ctx.catalog_columns[idx])
    errors = _key_errors(op, columns, right)
    if op.get("how", "left") not in JOIN_HOWS:
        errors.append(f"join.how는 left 또는 inner여야 합니다: {op.get('how')!r}")
    if errors:
        return errors, columns
    errors = _brought_errors(op, right)
    if errors:
        return errors, columns
    return [], join_result_columns(columns, join_brought_columns(op, right))


def _key_errors(op: dict, left: list[str], right: list[str]) -> list[str]:
    has_on = op.get("on") is not None
    has_pair = op.get("left_on") is not None or op.get("right_on") is not None
    if has_on and has_pair:
        return ["join은 on 또는 left_on·right_on 중 하나만 써야 합니다"]
    if not has_on and not has_pair:
        return ["join에는 on 또는 left_on·right_on이 필요합니다"]
    left_keys, right_keys = join_keys(op)
    if not (_str_list(left_keys) and _str_list(right_keys)):
        return ["join 키는 1개 이상의 컬럼명 배열이어야 합니다"]
    if len(left_keys) != len(right_keys):
        return ["join left_on·right_on의 길이가 같아야 합니다"]
    if len(left_keys) > MAX_JOIN_KEYS:
        return [f"join 키는 최대 {MAX_JOIN_KEYS}개입니다"]
    errors = [] if _WILDCARD in left else [
        f"없는 왼쪽 키 컬럼: {k!r}" for k in left_keys if k not in left
    ]
    errors += [f"오른쪽 원천에 없는 키 컬럼: {k!r}" for k in right_keys if k not in right]
    return errors


def _brought_errors(op: dict, right: list[str]) -> list[str]:
    columns = op.get("columns")
    if columns is None:
        return []
    if not _str_list(columns):
        return ["join.columns는 1개 이상의 컬럼명 배열이어야 합니다"]
    _, right_keys = join_keys(op)
    errors = [f"오른쪽 원천에 없는 컬럼: {c!r}" for c in columns if c not in right]
    errors += [f"키 컬럼은 join.columns에 넣지 마세요: {c!r}" for c in columns if c in right_keys]
    if len(set(columns)) != len(columns):
        errors.append("join.columns에 중복 컬럼이 있습니다")
    return errors


def _str_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(
        isinstance(v, str) and v for v in value
    )
