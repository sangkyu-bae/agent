"""데모 원장 데이터 생성기 (excel-report-pivot-sources Design §8.5).

같은 시드로 4종을 만든다 — 세 경로(첨부·위키·DB) E2E 가 같은 숫자를 쓰고,
기대값은 pandas·엑셀 생성기 코드 없이 순수 파이썬으로 계산한다(같은 버그 공유 방지).

  ledger_demo.xlsx      긴 표(부서·기간·계정·금액) — 첨부 경로
  ledger_demo_wiki.md   같은 행의 마크다운 표 + 설명 — 위키 경로
  ledger_demo_seed.sql  mcp-ledger-server db/schema.sql 와 같은 DDL + INSERT — DB 경로
  expected.json         보고서 5항목 × 부서 × 월 + 연간합계 + 합계행

빈칸 검증: 2개 부서 × 1개월은 퇴직급여 행이 없다 → 퇴직급여 시트는 빈칸,
인건비합계는 급여만(덧셈에서 빈칸=0, Design §3.1).

사용 (idt/ 에서):  python scripts/demo_ledger/generate.py <out_dir>
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

SEED = 20261201
DEPARTMENTS = [
    "영업1팀",
    "영업2팀",
    "영업3팀",
    "마케팅팀",
    "인사팀",
    "재무팀",
    "IT개발팀",
    "IT운영팀",
    "고객지원팀",
    "리스크관리팀",
]
PERIODS = [f"2026-{m:02d}" for m in range(1, 13)]
ACCOUNTS = ["급여", "퇴직급여", "경비"]
# 퇴직급여 행이 없는 (부서, 기간) — 빈칸 규칙 검증용
MISSING_RETIREMENT = {("인사팀", "2026-03"), ("IT운영팀", "2026-08")}
COLUMNS = ["부서", "기간", "계정", "금액"]
ITEMS = ["급여", "퇴직급여", "인건비합계", "경비", "판관비합계"]


def make_rows() -> list[tuple[str, str, str, int]]:
    rng = random.Random(SEED)
    rows: list[tuple[str, str, str, int]] = []
    for dept in DEPARTMENTS:
        headcount = rng.randint(6, 18)
        for period in PERIODS:
            pay = headcount * rng.randint(380, 520) * 10_000
            rows.append((dept, period, "급여", pay))
            if (dept, period) not in MISSING_RETIREMENT:
                rows.append((dept, period, "퇴직급여", round(pay / 12, -4)))
            rows.append((dept, period, "경비", rng.randint(150, 900) * 10_000))
    return [(d, p, a, int(v)) for d, p, a, v in rows]


def expected(rows: list[tuple[str, str, str, int]]) -> dict:
    """항목별 {부서: {월: 값|None}}, 연간합계, 합계행. None = 빈칸."""
    cell: dict[tuple[str, str, str], int] = {}
    for dept, period, account, amount in rows:
        cell[(dept, period, account)] = cell.get((dept, period, account), 0) + amount
    out: dict[str, dict] = {}
    for item in ITEMS:
        table = {
            dept: {p: _item_value(cell, item, dept, p) for p in PERIODS}
            for dept in DEPARTMENTS
        }
        out[item] = {
            "rows": table,
            "row_totals": {d: _sum(table[d].values()) for d in DEPARTMENTS},
            "column_totals": {
                p: _sum(table[d][p] for d in DEPARTMENTS) for p in PERIODS
            },
        }
        out[item]["grand_total"] = _sum(out[item]["row_totals"].values())
    return out


def _item_value(cell: dict, item: str, dept: str, period: str) -> int | None:
    def get(account: str) -> int | None:
        return cell.get((dept, period, account))

    if item in ("급여", "퇴직급여", "경비"):
        return get(item)
    labor = _add(get("급여"), get("퇴직급여"))
    if item == "인건비합계":
        return labor
    return _add(labor, get("경비"))  # 판관비합계


def _add(a: int | None, b: int | None) -> int | None:
    """덧셈 빈칸 규칙(Design §3.1): 한쪽 빈칸=0, 둘 다 빈칸=빈칸."""
    if a is None and b is None:
        return None
    return (a or 0) + (b or 0)


def _sum(values) -> int | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def write_xlsx(rows, path: Path) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "원장"
    ws.append(COLUMNS)
    for row in rows:
        ws.append(list(row))
    wb.save(path)


def write_wiki(rows, path: Path) -> None:
    """넓은 표(부서·기간 한 행 + 계정별 컬럼). 위키 본문 상한 8,000자에 맞추고
    '넓은 표 → derive → pivot' 경로도 함께 검증한다. 빈 칸 = 전표 없음."""
    wide: dict[tuple[str, str], dict[str, int]] = {}
    for dept, period, account, amount in rows:
        wide.setdefault((dept, period), {})[account] = amount
    header = ["부서", "기간"] + ACCOUNTS
    lines = [
        "# 2026년 부서별 인건비·경비 (데모)",
        "",
        "부서·월별 계정 금액(원). 인사팀 2026-03, IT운영팀 2026-08은 퇴직급여가 없다(빈 칸).",
        "",
        "| " + " | ".join(header) + " |",
        "|" + "|".join(["---"] * len(header)) + "|",
    ]
    for dept in DEPARTMENTS:
        for period in PERIODS:
            vals = wide[(dept, period)]
            cells = [str(vals[a]) if a in vals else "" for a in ACCOUNTS]
            lines.append(f"| {dept} | {period} | " + " | ".join(cells) + " |")
    text = "\n".join(lines) + "\n"
    if len(text) > 8000:
        raise SystemExit(f"wiki content {len(text)} > 8000")
    path.write_text(text, encoding="utf-8")


def write_seed(rows, path: Path) -> None:
    values = ",\n".join(f"('{d}', '{p}', '{a}', {v})" for d, p, a, v in rows)
    path.write_text(
        "-- 데모 원장 시드 (scripts/demo_ledger/generate.py 산출, 시드 "
        f"{SEED}). 재실행 시 행을 비우고 다시 넣는다.\n"
        "CREATE DATABASE IF NOT EXISTS ledger_demo\n"
        "  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n"
        "CREATE TABLE IF NOT EXISTS ledger_demo.ledger_entry (\n"
        "  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '원장 행 id',\n"
        "  dept_name VARCHAR(50) NOT NULL COMMENT '부서명',\n"
        "  period CHAR(7) NOT NULL COMMENT '회계 기간 YYYY-MM',\n"
        "  account VARCHAR(50) NOT NULL COMMENT '계정과목명',\n"
        "  amount BIGINT NOT NULL COMMENT '금액(원)',\n"
        "  PRIMARY KEY (id),\n"
        "  KEY ix_period_dept (period, dept_name)\n"
        ") ENGINE=InnoDB COMMENT='데모 원장 — 부서·기간·계정별 금액';\n"
        "DELETE FROM ledger_demo.ledger_entry;\n"
        "INSERT INTO ledger_demo.ledger_entry (dept_name, period, account, amount) VALUES\n"
        f"{values};\n",
        encoding="utf-8",
    )


def main(out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = make_rows()
    write_xlsx(rows, out / "ledger_demo.xlsx")
    write_wiki(rows, out / "ledger_demo_wiki.md")
    write_seed(rows, out / "ledger_demo_seed.sql")
    (out / "expected.json").write_text(
        json.dumps(expected(rows), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"rows={len(rows)} out={out}")


if __name__ == "__main__":
    main(sys.argv[1])
