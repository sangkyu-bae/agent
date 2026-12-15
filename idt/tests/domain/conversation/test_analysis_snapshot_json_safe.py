"""구조 원천 저장 값의 JSON 안전 변환 (analysis-snapshot-json-safe).

엑셀 파서는 날짜 열을 pandas Timestamp 로, 빈 칸을 NaN 으로 남긴다. 이 값이
analysis_data(JSON 컬럼)에 그대로 들어가면 저장이 TypeError 로 실패해 실행 전체가
실패로 끝난다(2026-12-13 화면 시연 재현).
"""

import json
import math
from datetime import date, datetime

import pandas as pd
from src.domain.conversation.analysis_snapshot_policy import AnalysisSnapshotPolicy

POLICY = AnalysisSnapshotPolicy()


def _snapshot() -> dict:
    return {"version": 1, "question": "q", "items": [
        {"origin": "w", "kind": "raw_source", "content": "x", "truncated": False}
    ]}


def _source(rows: list[dict], columns: list) -> dict:
    return {
        "origin": "w",
        "kind": "raw_source",
        "excel": {
            "filename": "거래.xlsx",
            "sheets": {"거래": {
                "columns": columns, "data": rows, "row_count": len(rows),
            }},
        },
    }


def _rows(out: dict) -> list[dict]:
    return out["sources"][0]["excel"]["sheets"]["거래"]["data"]


def _dumps_strict(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


class TestJsonSafeSources:
    def test_pandas_timestamp_rows_become_json_serializable(self):
        df = pd.DataFrame({
            "거래일": pd.to_datetime(["2026-10-01", "2026-10-02"]),
            "금액": [700000, 1100000],
        })
        src = _source(df.to_dict(orient="records"), list(df.columns))
        out = POLICY.attach_sources(_snapshot(), [src])
        _dumps_strict(out)  # 예외 없이 직렬화
        assert _rows(out) == [
            {"거래일": "2026-10-01", "금액": 700000},
            {"거래일": "2026-10-02", "금액": 1100000},
        ]

    def test_datetime_with_time_keeps_time(self):
        src = _source([{"t": datetime(2026, 10, 1, 9, 30)}], ["t"])
        out = POLICY.attach_sources(_snapshot(), [src])
        assert _rows(out) == [{"t": "2026-10-01T09:30:00"}]

    def test_date_and_nat_and_nan(self):
        row = {"d": date(2026, 12, 1), "n": math.nan, "x": pd.NaT, "i": float("inf")}
        out = POLICY.attach_sources(_snapshot(), [_source([row], list(row))])
        _dumps_strict(out)
        assert _rows(out) == [{"d": "2026-12-01", "n": None, "x": None, "i": None}]

    def test_non_string_column_headers(self):
        head = pd.Timestamp("2026-10-01")
        src = _source([{head: 1}], [head, 3])
        out = POLICY.attach_sources(_snapshot(), [src])
        _dumps_strict(out)
        sheet = out["sources"][0]["excel"]["sheets"]["거래"]
        assert sheet["columns"] == ["2026-10-01", 3]
        assert sheet["data"] == [{"2026-10-01": 1}]

    def test_plain_values_unchanged_and_input_not_mutated(self):
        rows = [{"코드": "001", "금액": 1.5, "건수": 2, "여부": True, "비고": None}]
        src = _source(rows, list(rows[0]))
        out = POLICY.attach_sources(_snapshot(), [src])
        assert _rows(out) == rows
        assert src["excel"]["sheets"]["거래"]["data"] is rows

    def test_numpy_scalars(self):
        import numpy as np

        row = {"a": np.int64(3), "b": np.float64(2.5), "c": np.float64("nan")}
        out = POLICY.attach_sources(_snapshot(), [_source([row], list(row))])
        _dumps_strict(out)
        assert _rows(out) == [{"a": 3, "b": 2.5, "c": None}]
