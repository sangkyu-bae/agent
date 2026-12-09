"""도구 입력 인자 요약 — wizard-tool-dependencies Design §3.1 (T-10, SC-7)."""
from src.domain.tool_catalog.args_summary import (
    MAX_ARGS,
    MAX_CHARS,
    summarize_input_schema,
)


def test_required_and_description():
    schema = {
        "type": "object",
        "properties": {
            "symbol": {"type": "string", "description": "6자리 종목코드"},
            "start_date": {"type": "string", "description": "시작일 YYYYMMDD"},
        },
        "required": ["symbol"],
    }
    assert summarize_input_schema(schema) == (
        "symbol — 6자리 종목코드 (필수); start_date — 시작일 YYYYMMDD"
    )


def test_missing_description_uses_type():
    schema = {"properties": {"limit": {"type": "integer"}}}
    assert summarize_input_schema(schema) == "limit — integer"


def test_multiline_description_flattened():
    schema = {"properties": {"q": {"description": "검색어\n  여러 줄"}}}
    assert summarize_input_schema(schema) == "q — 검색어 여러 줄"


def test_caps_args_and_chars():
    many = {f"a{i}": {"description": "x" * 80} for i in range(MAX_ARGS + 3)}
    text = summarize_input_schema({"properties": many})
    assert text is not None
    assert len(text) <= MAX_CHARS
    assert "a0" in text and f"a{MAX_ARGS}" not in text


def test_irregular_returns_none():
    for bad in (None, {}, {"properties": {}}, {"properties": []}, "x", 3):
        assert summarize_input_schema(bad) is None


def test_skips_non_dict_property():
    schema = {"properties": {"ok": {"description": "좋음"}, "bad": "string"}}
    assert summarize_input_schema(schema) == "ok — 좋음; bad"


# ── Act-1 (Check I-1): docstring Args: 절 보충 ─────────────────────────────
# KIS·DART MCP 는 인자 설명을 docstring Args: 절에만 둔다 — FastMCP 는 이를
# inputSchema 로 옮기지 않아 요약이 "symbol — string" 처럼 타입뿐이었다.
_DOC = """
    종목의 현재가를 조회합니다.

    Args:
        symbol: 국내는 6자리 종목코드(예: "005930"), 미국은 티커(예: "AAPL")
        market (str): 시장. "KRX"(기본) / 미국 "NAS"
            — 미국은 서버 설정이 켜져 있을 때만
        limit: 이 설명은 스키마 설명에 진다

    Returns:
        dict: 결과
    """
_SCHEMA = {
    "properties": {
        "symbol": {"type": "string"},
        "market": {"type": "string"},
        "limit": {"type": "integer", "description": "최대 건수"},
        "extra": {"type": "boolean"},
    },
    "required": ["symbol"],
}


def test_docstring_args_fill_missing_descriptions():
    text = summarize_input_schema(_SCHEMA, _DOC)
    parts = text.split("; ")
    assert parts[0].startswith('symbol — 국내는 6자리 종목코드(예: "005930")')
    assert parts[0].endswith("(필수)")
    # 이어지는 줄은 한 줄로 합친다
    assert parts[1].startswith('market — 시장. "KRX"(기본) / 미국 "NAS" — 미국은')
    # 스키마 설명이 있으면 그것이 이긴다
    assert parts[2] == "limit — 최대 건수"
    # 어디에도 설명이 없으면 지금처럼 type
    assert parts[3] == "extra — boolean"


def test_docstring_arg_description_capped():
    doc = "Args:\n    q: " + "가" * 200 + "\n"
    text = summarize_input_schema({"properties": {"q": {"type": "string"}}}, doc)
    assert len(text) <= 4 + 100 and text.endswith("…")


def test_no_args_section_unchanged():
    plain = summarize_input_schema(_SCHEMA)
    assert summarize_input_schema(_SCHEMA, "설명만 있음") == plain
