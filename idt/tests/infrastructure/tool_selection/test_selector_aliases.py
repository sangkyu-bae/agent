"""셀렉터 번호 id·서버 묶음 — tool-recommendation-coverage §3.3~3.4, §8.3 (P·S)."""

from src.domain.tool_selection.aliasing import build_alias_book
from src.domain.tool_selection.policies import SelectionReason
from src.domain.tool_selection.schemas import ToolCandidate, ToolSource
from src.infrastructure.tool_selection.prompts import (
    MAX_SERVER_DESCRIPTION_CHARS,
    SELECTOR_SYSTEM_PROMPT,
    build_user_prompt,
)

from tests.infrastructure.tool_selection.test_llm_tool_selector import (
    _build,
    _candidates,
    _FakeLLM,
)


def _mcp(server, tool, server_name=None, desc="", server_desc=None):
    return ToolCandidate(
        tool_id=f"mcp:{server}:{tool}",
        name=f"{server}_{tool}",
        description=desc,
        source=ToolSource.MCP,
        server_name=server_name,
        server_description=server_desc,
    )


class _Capturing(_FakeLLM):
    def __init__(self, content):
        super().__init__(content)
        self.messages = None

    async def ainvoke(self, messages, **kwargs):
        self.messages = messages
        return await super().ainvoke(messages, **kwargs)


class TestPrompt:
    def test_p1_grouped_render_with_aliases(self):
        cands = [
            ToolCandidate(tool_id="internal:excel_export", name="excel_export",
                          description="엑셀 파일을 만든다"),
            _mcp("dart", "find_corp", "mcp-dart-server", "고유번호를 조회한다",
                 "공시" * 100),
        ]
        text = build_user_prompt("보고서", build_alias_book(cands))
        assert "질의: 보고서" in text
        assert "[내부 도구]" in text
        assert "- t1 | excel_export | 엑셀 파일을 만든다" in text
        assert "- t2 | find_corp | 고유번호를 조회한다" in text
        header = next(
            line for line in text.splitlines() if line.startswith("[mcp-dart-server]")
        )
        assert len(header) <= len("[mcp-dart-server] ") + MAX_SERVER_DESCRIPTION_CHARS
        # 실제 tool_id 는 프롬프트에 없다 — 모델이 베낄 대상이 없음
        assert "mcp:dart:find_corp" not in text

    def test_p2_system_prompt_rules(self):
        text = SELECTOR_SYSTEM_PROMPT.format(top_k=12)
        assert "12" in text
        assert "번호" in text and "t1" in text
        assert "조회 도구" in text
        for server in ("dart", "DART", "kis", "KIS"):
            assert server not in text


class TestSelector:
    async def test_s1_aliases_resolved_to_real_ids(self):
        selector, _ = _build(_FakeLLM('{"tool_ids": ["t1", "t3"]}'), top_k=3)
        result = await selector.select("질의", _candidates(5))
        assert result.selected_ids == ("internal:tool_0", "internal:tool_2")
        assert result.reason is None

    async def test_s2_real_ids_still_accepted(self):
        selector, _ = _build(_FakeLLM('{"tool_ids": ["internal:tool_4"]}'), top_k=3)
        result = await selector.select("질의", _candidates(5))
        assert result.selected_ids == ("internal:tool_4",)

    async def test_s3_unknown_alias_dropped(self):
        selector, _ = _build(_FakeLLM('{"tool_ids": ["t99"]}'), top_k=3)
        result = await selector.select("질의", _candidates(5))
        assert result.reason == SelectionReason.EMPTY_SELECTION
        assert result.dropped_ids == ("t99",)

    async def test_s4_required_merge_kept(self):
        selector, _ = _build(_FakeLLM('{"tool_ids": ["t2"]}'), top_k=3)
        result = await selector.select(
            "질의", _candidates(5), required_ids=["internal:tool_4"]
        )
        assert result.final_ids == ("internal:tool_1", "internal:tool_4")

    async def test_prompt_uses_grouped_aliases(self):
        llm = _Capturing('{"tool_ids": ["t1"]}')
        selector, _ = _build(llm, top_k=2)
        cands = [*_candidates(2), _mcp("kis", "get_quote", "mcp-kis-server"),
                 _mcp("kis", "get_price_history", "mcp-kis-server")]
        await selector.select("주가", cands)
        system, user = llm.messages[0][1], llm.messages[1][1]
        assert "2개" in system or "2" in system
        assert "[mcp-kis-server]" in user
        assert "- t3 | get_quote |" in user
