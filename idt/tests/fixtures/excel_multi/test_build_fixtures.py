"""excel-multi-source-join Design §8.5 — E2E 픽스처 생성 스크립트 검증.

업무 용어 없는 일반 컬럼명(구분·코드·금액·등급)으로 작은 xlsx 를 만든다.
- 월별 5개(같은 컬럼 4개 + 컬럼 하나가 더 있는 1개)
- 기준 파일(키 "001" 형식 텍스트), 거래 파일(키 숫자)
- 키 중복 기준 파일(join 상한 초과용)
"""
import pandas as pd

from tests.fixtures.excel_multi.build_fixtures import build_all, expected_values


def test_builds_all_files(tmp_path):
    paths = build_all(tmp_path)
    names = sorted(p.name for p in paths)
    assert names == sorted([
        "월별_01.xlsx", "월별_02.xlsx", "월별_03.xlsx", "월별_04.xlsx", "월별_05.xlsx",
        "기준.xlsx", "거래.xlsx", "기준_중복.xlsx",
    ])


def test_monthly_files_share_columns_except_one(tmp_path):
    build_all(tmp_path)
    cols = [
        list(pd.read_excel(tmp_path / f"월별_0{i}.xlsx").columns) for i in range(1, 6)
    ]
    assert cols[0] == ["월", "구분", "금액"]
    assert cols[1] == cols[2] == cols[3] == cols[0]
    assert cols[4] == ["월", "구분", "금액", "비고"]


def test_reference_keys_are_zero_padded_text(tmp_path):
    build_all(tmp_path)
    ref = pd.read_excel(tmp_path / "기준.xlsx", dtype=str)
    assert ref["코드"].tolist()[:2] == ["001", "002"]
    trades = pd.read_excel(tmp_path / "거래.xlsx")
    assert pd.api.types.is_integer_dtype(trades["코드"])


def test_expected_values_match_files(tmp_path):
    build_all(tmp_path)
    exp = expected_values()
    monthly_rows = sum(
        len(pd.read_excel(tmp_path / f"월별_0{i}.xlsx")) for i in range(1, 6)
    )
    assert exp["union_rows"] == monthly_rows
    trades = pd.read_excel(tmp_path / "거래.xlsx")
    ref = pd.read_excel(tmp_path / "기준.xlsx", dtype={"코드": str})
    ref["코드"] = ref["코드"].astype(int)
    merged = trades.merge(ref, on="코드", how="inner")
    assert exp["grade_totals"] == merged.groupby("등급")["금액"].sum().to_dict()
    dup = pd.read_excel(tmp_path / "기준_중복.xlsx")
    assert dup["코드"].duplicated().sum() >= len(trades)
