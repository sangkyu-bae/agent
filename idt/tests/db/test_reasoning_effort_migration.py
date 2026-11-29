"""agent-reasoning-effort §3.3 — V105 와 ORM 컬럼 대조."""
import re
from pathlib import Path

from src.infrastructure.agent_builder.models import AgentDefinitionModel
from src.infrastructure.persistence.models.agent_run import AgentRunModel

MIGRATION_DIR = Path(__file__).resolve().parents[2] / "db" / "migration"


def _sql() -> str:
    files = list(MIGRATION_DIR.glob("V105__*.sql"))
    assert len(files) == 1, f"V105 마이그레이션이 정확히 1개여야 함: {files}"
    return files[0].read_text(encoding="utf-8")


def test_v105_adds_reasoning_effort_to_both_tables():
    sql = _sql()
    tables = re.findall(r"ALTER TABLE\s+(\w+)\s+ADD COLUMN\s+reasoning_effort", sql)
    assert sorted(tables) == ["agent_definition", "ai_run"]


def test_orm_models_map_column_with_comment():
    for model in (AgentDefinitionModel, AgentRunModel):
        column = model.__table__.columns["reasoning_effort"]
        assert column.nullable is True
        assert column.comment
