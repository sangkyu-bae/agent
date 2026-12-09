"""프롬프트 생성기 번호 표기·입력 인자 줄 — wizard-tool-dependencies §2.1 (T-8, T-9)."""
import pytest
from src.domain.prompt_composer.schemas import ToolMeta
from src.infrastructure.prompt_composer.adapter import _PromptDraft

from tests.infrastructure.prompt_composer.test_adapter import _adapter, _Chain

KIS = "mcp:de681d81:get_quote"
DART = "mcp:dab84266:get_financials"

_METAS = (
    ToolMeta(tool_id="internal:excel_export", name="엑셀 내보내기",
             description="표를 엑셀로", source="internal"),
    ToolMeta(tool_id=KIS, name="get_quote", description="현재가", source="mcp",
             server_name="mcp-kis-server",
             args_summary="symbol — 6자리 종목코드 (필수)"),
    ToolMeta(tool_id=DART, name="get_financials", description="재무제표",
             source="mcp", server_name="mcp-dart-server"),
)


def _draft(*tool_ids: str) -> _PromptDraft:
    return _PromptDraft.model_validate({
        "purpose": "보고서 에이전트",
        "tool_guides": [
            {"tool_id": t, "when": "w", "how": "h", "caution": "c"} for t in tool_ids
        ],
    })


@pytest.mark.asyncio
async def test_t8_tools_block_uses_alias_and_server_header():
    chain = _Chain(result=_draft())
    await _adapter(chain).generate("요청", _METAS, None, [], "r")
    block = chain.calls[0]["tools_block"]
    assert "de681d81" not in block and "internal:excel_export" not in block
    assert "[t1] 엑셀 내보내기 — 표를 엑셀로" in block
    assert "[mcp-dart-server]" in block and "[t2] get_financials — 재무제표" in block
    assert "[t3] get_quote — 현재가" in block


@pytest.mark.asyncio
async def test_t9_args_line_only_when_summary_present():
    # Plan SC-7
    chain = _Chain(result=_draft())
    await _adapter(chain).generate("요청", _METAS, None, [], "r")
    lines = chain.calls[0]["tools_block"].splitlines()
    quote = next(i for i, line in enumerate(lines) if "get_quote" in line)
    assert lines[quote + 1] == "  입력: symbol — 6자리 종목코드 (필수)"
    assert sum("입력:" in line for line in lines) == 1


@pytest.mark.asyncio
async def test_t8_alias_guides_resolved_before_sections():
    chain = _Chain(result=_draft("t3", "T1", "mcp:wrong-server:get_financials"))
    sections, degraded, _, _ = await _adapter(chain).generate(
        "요청", _METAS, None, [], "r")
    assert not degraded
    assert [g.tool_id for g in sections.tool_guides] == [
        KIS, "internal:excel_export", DART]
    assert sections.tool_guides[0].name == "get_quote"


@pytest.mark.asyncio
async def test_alias_in_section_text_becomes_tool_name():
    # module-5 실측 결함: 번호는 프롬프트 밖에서 의미가 없다
    draft = _PromptDraft.model_validate({
        "purpose": "t3 로 시세를 본다",
        "tool_guides": [{"tool_id": "t3", "when": "[t3] 현재가 필요할 때",
                         "how": "t2 결과와 함께", "caution": "c"}],
        "principles": ["t1 로 마무리"],
    })
    sections, degraded, _, _ = await _adapter(_Chain(result=draft)).generate(
        "요청", _METAS, None, [], "r")
    assert not degraded
    assert sections.purpose == "get_quote 로 시세를 본다"
    guide = sections.tool_guides[0]
    assert guide.tool_id == KIS
    assert guide.when == "get_quote 현재가 필요할 때"
    assert guide.how == "get_financials 결과와 함께"
    assert sections.principles == ("엑셀 내보내기 로 마무리",) or \
        list(sections.principles) == ["엑셀 내보내기 로 마무리"]
