"""excel-multi-source-join Design §8.5 — E2E 픽스처 xlsx 생성.

사용: `python -m tests.fixtures.excel_multi.build_fixtures <출력 폴더>`
업무 용어 없는 일반 컬럼명만 쓴다. 기대값은 expected_values() 가 같은 데이터로 계산한다.
"""
import sys
from pathlib import Path

from openpyxl import Workbook

_MONTHS = ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05"]
_GROUPS = ["가", "나", "다", "라"]
# 기준 파일: 키는 앞자리 0 텍스트, 거래 파일 키는 숫자 → 정규화 매칭 확인용
_REFERENCE = [("001", "S"), ("002", "A"), ("003", "A"), ("004", "B"), ("005", "B")]
_TRADES = [(1, 100), (2, 200), (3, 300), (4, 400), (5, 500), (1, 150), (2, 250), (6, 999)]
_DUP_REPEAT = 3  # 기준_중복: 키마다 3번 → join 결과가 왼쪽의 2배를 넘는다


def _monthly_rows(month_idx: int) -> list[list]:
    return [
        [_MONTHS[month_idx], group, (month_idx + 1) * 10 + g_idx]
        for g_idx, group in enumerate(_GROUPS)
    ]


def _write(path: Path, header: list[str], rows: list[list]) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(header)
    for row in rows:
        ws.append(row)
    wb.save(path)
    return path


def build_all(out_dir: Path) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for i in range(4):
        paths.append(_write(
            out_dir / f"월별_0{i + 1}.xlsx", ["월", "구분", "금액"], _monthly_rows(i),
        ))
    # 다섯째 파일만 컬럼이 하나 더 있다 — union 은 합집합 + 빈칸
    fifth = [row + ["확인"] for row in _monthly_rows(4)]
    paths.append(_write(out_dir / "월별_05.xlsx", ["월", "구분", "금액", "비고"], fifth))
    paths.append(_write(out_dir / "기준.xlsx", ["코드", "등급"], [list(r) for r in _REFERENCE]))
    paths.append(_write(out_dir / "거래.xlsx", ["코드", "금액"], [list(r) for r in _TRADES]))
    dup = [list(r) for r in _REFERENCE for _ in range(_DUP_REPEAT)]
    paths.append(_write(out_dir / "기준_중복.xlsx", ["코드", "등급"], dup))
    return paths


def expected_values() -> dict:
    """E1·E2 판정 기준값 (pandas 없이 같은 데이터로 계산)."""
    grade = {int(code): g for code, g in _REFERENCE}
    totals: dict[str, int] = {}
    for code, amount in _TRADES:
        if code in grade:
            totals[grade[code]] = totals.get(grade[code], 0) + amount
    return {
        "union_rows": len(_MONTHS) * len(_GROUPS),
        "grade_totals": totals,
        "unmatched_trades": sum(1 for code, _ in _TRADES if code not in grade),
    }


if __name__ == "__main__":
    for p in build_all(Path(sys.argv[1] if len(sys.argv) > 1 else "excel_multi_out")):
        sys.stdout.write(f"{p}\n")
