"""ORM 모델 ↔ V100·V102·V106·V108·V109·V110 DDL 일치 — 테이블·컬럼·COMMENT
가 같아야 한다 (idt/CLAUDE.md DDL 규칙).

stock-analysis-agents design §3.3, market-index-ytd-chart design §3.3,
ma-judgement-criteria design §3.3(V106 ALTER ADD/MODIFY 를 CREATE 결과에 덧입힌다).
두 곳을 따로 고치다 어긋나는 것을 막는다.
"""

import re
from pathlib import Path

from src.infrastructure.market_analysis import models  # noqa: F401 — 메타데이터 등록
from src.infrastructure.persistence.models.base import Base

_MIGRATION = Path(__file__).resolve().parents[3] / "db" / "migration"
_DDLS = (
    _MIGRATION / "V100__create_market_analysis_tables.sql",
    _MIGRATION / "V102__create_ma_index_daily.sql",
    _MIGRATION / "V108__ma_market_brief.sql",
    _MIGRATION / "V122__create_ma_decision_outcome.sql",
)
_ALTERS = (
    _MIGRATION / "V106__ma_judgement_criteria.sql",
    _MIGRATION / "V108__ma_market_brief.sql",
    _MIGRATION / "V109__ma_market_brief_research_text.sql",
    _MIGRATION / "V110__ma_setting_industry_f2_mode.sql",
    _MIGRATION / "V111__ma_setting_reentry_mode.sql",
    _MIGRATION / "V112__ma_setting_fundamental_gate_mode.sql",
    _MIGRATION / "V113__ma_setting_journal_recall_mode.sql",
    _MIGRATION / "V114__ma_setting_correlation_mode.sql",
    _MIGRATION / "V115__ma_setting_distribution_mode.sql",
    _MIGRATION / "V116__ma_setting_regime_price_limits.sql",
    _MIGRATION / "V117__ma_setting_fundamental_server_mode.sql",
    _MIGRATION / "V118__ma_setting_position_sizing.sql",
    _MIGRATION / "V119__ma_setting_extra_confirmation.sql",
    _MIGRATION / "V123__ma_setting_level_candidates.sql",
    _MIGRATION / "V124__ma_decision_outcome_level_fill.sql",
    _MIGRATION / "V125__ma_setting_high_position.sql",
    _MIGRATION / "V126__ma_round_item_volume.sql",
)

EXPECTED_TABLES = {
    "ma_index_daily",
    "ma_setting",
    "ma_role_agent",
    "ma_round",
    "ma_round_item",
    "ma_report",
    "ma_report_section",
    "ma_evidence",
    "ma_decision",
    "ma_position",
    "ma_market_regime",
    "ma_equity_snapshot",
    "ma_journal",
    "ma_principle",
    "ma_market_brief",
    "ma_decision_outcome",
    "ma_outcome_run",
}


def _ddl_tables() -> dict[str, dict]:
    sql = "\n".join(
        line
        for ddl in _DDLS
        for line in ddl.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    )
    tables: dict[str, dict] = {}
    for block in re.finditer(
        r"CREATE TABLE (\w+) \((.*?)\n\) ENGINE=.*?COMMENT='([^']*)';", sql, re.S
    ):
        name, body, table_comment = block.group(1), block.group(2), block.group(3)
        columns = {}
        for line in body.splitlines():
            m = re.match(r"\s+(\w+) .*COMMENT '([^']*)',?$", line)
            if m and m.group(1).upper() not in {
                "PRIMARY",
                "UNIQUE",
                "KEY",
                "CONSTRAINT",
            }:
                columns[m.group(1)] = m.group(2)
        tables[name] = {"comment": table_comment, "columns": columns}
    _apply_alters(tables)
    return tables


def _apply_alters(tables: dict[str, dict]) -> None:
    for ddl in _ALTERS:
        sql = ddl.read_text(encoding="utf-8")
        for block in re.finditer(r"ALTER TABLE (\w+)\s+(.*?);", sql, re.S):
            columns = tables[block.group(1)]["columns"]
            for m in re.finditer(
                r"(?:ADD|MODIFY) COLUMN (\w+) [^\n]*?COMMENT '([^']*)'", block.group(2)
            ):
                columns[m.group(1)] = m.group(2)


def test_ddl_declares_expected_tables():
    assert set(_ddl_tables()) == EXPECTED_TABLES


def test_models_match_ddl_columns_and_comments():
    ddl = _ddl_tables()
    for name in EXPECTED_TABLES:
        table = Base.metadata.tables[name]
        assert table.comment == ddl[name]["comment"], name
        model_cols = {c.name: c.comment for c in table.columns}
        assert model_cols == ddl[name]["columns"], name
