"""excel-multi-source-join Design §10.3: 설정 3개 기본값과 main.py 배선."""
from pathlib import Path

from src.config import Settings


def test_defaults():
    fields = Settings.model_fields
    assert fields["agent_attachment_excel_max_count"].default == 5
    assert fields["excel_join_max_row_ratio"].default == 2
    assert fields["excel_analysis_input_max_chars"].default == 60_000


def test_main_wires_settings():
    main = Path("src/api/main.py").read_text(encoding="utf-8")
    assert "excel_max_count=settings.agent_attachment_excel_max_count" in main
    assert "join_max_row_ratio=settings.excel_join_max_row_ratio" in main
    assert main.count(
        "analysis_input_max_chars=settings.excel_analysis_input_max_chars"
    ) == 2


def test_env_example_lists_settings():
    env = Path(".env.example").read_text(encoding="utf-8")
    for key in (
        "AGENT_ATTACHMENT_EXCEL_MAX_COUNT=5",
        "EXCEL_JOIN_MAX_ROW_RATIO=2",
        "EXCEL_ANALYSIS_INPUT_MAX_CHARS=60000",
    ):
        assert key in env
