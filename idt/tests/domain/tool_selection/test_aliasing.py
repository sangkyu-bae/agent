"""도구 후보 번호·묶음 — tool-recommendation-coverage Design §3.1, §8.2 (A-1~A-6)."""

from src.domain.tool_selection.aliasing import (
    INTERNAL_GROUP_KEY,
    build_alias_book,
    display_name,
    group_key,
)
from src.domain.tool_selection.schemas import ToolCandidate, ToolSource


def _internal(name: str) -> ToolCandidate:
    return ToolCandidate(tool_id=f"internal:{name}", name=name)


def _mcp(server: str, tool: str, server_name=None, server_description=None):
    return ToolCandidate(
        tool_id=f"mcp:{server}:{tool}",
        name=f"{server}_{tool}",
        source=ToolSource.MCP,
        server_name=server_name,
        server_description=server_description,
    )


def _sample():
    return [
        _mcp("kis", "get_quote", "mcp-kis-server", "한투 시세"),
        _internal("tavily_search"),
        _mcp("dart", "find_corp", "mcp-dart-server", "DART 공시"),
        _mcp("kis", "get_price_history", "mcp-kis-server", "한투 시세"),
        _internal("document_generator"),
    ]


class TestBuild:
    def test_a1_group_order_and_alias_follow_render_order(self):
        book = build_alias_book(_sample())
        assert [g.key for g in book.groups] == [
            INTERNAL_GROUP_KEY,
            "mcp:dart",
            "mcp:kis",
        ]
        assert [g.title for g in book.groups] == [
            "내부 도구",
            "mcp-dart-server",
            "mcp-kis-server",
        ]
        rendered = [(a, c.tool_id) for g in book.groups for a, c in g.members]
        assert rendered == [
            ("t1", "internal:tavily_search"),
            ("t2", "internal:document_generator"),
            ("t3", "mcp:dart:find_corp"),
            ("t4", "mcp:kis:get_quote"),
            ("t5", "mcp:kis:get_price_history"),
        ]
        assert book.groups[2].description == "한투 시세"

    def test_a2_same_candidates_same_aliases(self):
        first = build_alias_book(_sample())
        second = build_alias_book(list(_sample()))
        assert first == second

    def test_a4_missing_server_name_gets_deterministic_title(self):
        book = build_alias_book([_mcp("zzz", "a"), _mcp("aaa", "b")])
        titles = [g.title for g in book.groups]
        assert titles == ["MCP 도구 1", "MCP 도구 2"]
        # 이름 없는 묶음은 server key 순으로 번호가 붙는다
        assert [g.key for g in book.groups] == ["mcp:aaa", "mcp:zzz"]

    def test_a5_duplicate_tool_id_kept_once(self):
        book = build_alias_book([_internal("a"), _internal("a"), _internal("b")])
        ids = [c.tool_id for g in book.groups for _, c in g.members]
        assert ids == ["internal:a", "internal:b"]

    def test_empty(self):
        book = build_alias_book([])
        assert book.groups == ()
        assert book.resolve(["t1"]) == ["t1"]


class TestResolve:
    def test_a3_aliases_resolved_others_passed_through(self):
        book = build_alias_book(_sample())
        assert book.resolve(["t3", " T4 ", "t99", "internal:tavily_search", 7]) == [
            "mcp:dart:find_corp",
            "mcp:kis:get_quote",
            "t99",
            "internal:tavily_search",
            7,
        ]


class TestHelpers:
    def test_group_key(self):
        assert group_key("mcp:dart:find_corp") == "mcp:dart"
        assert group_key("internal:x") == INTERNAL_GROUP_KEY
        assert group_key("weird") == INTERNAL_GROUP_KEY

    def test_a6_display_name(self):
        assert display_name(_mcp("dart", "find_corp")) == "find_corp"
        assert display_name(_internal("excel_export")) == "excel_export"
