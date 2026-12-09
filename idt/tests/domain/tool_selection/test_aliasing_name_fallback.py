"""이름 유일 보정·공용 렌더 — wizard-tool-dependencies Design §3.1, §8.2 (T-1~T-4)."""

from src.domain.tool_selection.aliasing import (
    build_alias_book,
    group_key,
    render_alias_lines,
)
from src.domain.tool_selection.schemas import ToolCandidate, ToolSource

KIS = "de681d81-kis"
DART = "dab84266-dart"


def _mcp(server: str, tool: str, server_name: str | None = None) -> ToolCandidate:
    return ToolCandidate(
        tool_id=f"mcp:{server}:{tool}",
        name=f"{server}_{tool}",
        description=f"{tool} 설명",
        source=ToolSource.MCP,
        server_name=server_name,
    )


def _internal(tool_id: str, name: str = "") -> ToolCandidate:
    return ToolCandidate(tool_id=tool_id, name=name or tool_id, description="내부")


def _book():
    return build_alias_book(
        [
            _mcp(KIS, "get_quote", "mcp-kis-server"),
            _mcp(DART, "get_financials", "mcp-dart-server"),
            _mcp(DART, "list_disclosures", "mcp-dart-server"),
            _mcp(KIS, "list_disclosures", "mcp-kis-server"),  # 이름 중복
            _internal("internal:excel_export", "엑셀 내보내기"),
        ]
    )


class TestResolveWithNameFallback:
    def test_t1_alias_any_case_and_brackets(self):
        book = _book()
        out = book.resolve_with_name_fallback(["t1", "[T2]", " t3 "])
        assert out.ids == [
            "internal:excel_export",
            f"mcp:{DART}:get_financials",
            f"mcp:{DART}:list_disclosures",
        ]
        assert out.name_fixed == ()

    def test_t2_wrong_server_uuid_fixed_when_name_unique(self):
        # Plan SC-1 — 진단 3/3 재현: 서버 UUID 를 KIS 것으로 옮겨 적음
        out = _book().resolve_with_name_fallback([f"mcp:{KIS}:get_financials"])
        assert out.ids == [f"mcp:{DART}:get_financials"]
        assert out.name_fixed == (
            (f"mcp:{KIS}:get_financials", f"mcp:{DART}:get_financials"),
        )

    def test_t3_ambiguous_name_not_fixed(self):
        # Plan SC-8 — 같은 이름이 두 서버에 있으면 보정하지 않는다
        raw = "mcp:other-server:list_disclosures"
        out = _book().resolve_with_name_fallback([raw, "list_disclosures"])
        assert out.ids == [raw, "list_disclosures"]
        assert out.name_fixed == ()

    def test_t4_internal_notations_resolve_to_candidate_id(self):
        out = _book().resolve_with_name_fallback(["excel_export"])
        assert out.ids == ["internal:excel_export"]

    def test_t4_bare_candidate_accepts_internal_prefix(self):
        # composer 후보는 내부 도구를 접두 없이 쓴다
        book = build_alias_book([_internal("excel_export", "엑셀")])
        out = book.resolve_with_name_fallback(["internal:excel_export"])
        assert out.ids == ["excel_export"]

    def test_exact_id_kept_and_non_string_passthrough(self):
        exact = f"mcp:{KIS}:get_quote"
        out = _book().resolve_with_name_fallback([exact, 3, None, "t99"])
        assert out.ids == [exact, 3, None, "t99"]

    def test_resolve_one(self):
        book = _book()
        assert book.resolve_one("t2") == f"mcp:{DART}:get_financials"
        assert book.resolve_one("nope") == "nope"


class TestGroupKeyServerLevel:
    def test_server_level_id_joins_its_server_group(self):
        assert group_key("mcp_abc") == "mcp:abc"
        assert group_key("mcp:abc:tool") == "mcp:abc"
        assert group_key("excel_export") == "internal"


class TestRenderAliasLines:
    def test_lines_use_alias_not_real_id(self):
        text = render_alias_lines(_book(), describe=lambda c: c.description)
        assert DART not in text and KIS not in text
        assert "[mcp-dart-server]" in text
        assert "- [t2] get_financials — get_financials 설명" in text
        assert "- [t1] 엑셀 내보내기 — 내부" in text

    def test_extra_line_only_when_present(self):
        text = render_alias_lines(
            _book(),
            describe=lambda c: "",
            extra=lambda c: "입력: symbol" if c.tool_id.endswith("get_quote") else None,
        )
        quote_line = next(i for i, l in enumerate(text.splitlines()) if "get_quote" in l)
        assert text.splitlines()[quote_line + 1] == "  입력: symbol"
        assert text.count("입력:") == 1
        assert "- [t1] 엑셀 내보내기" in text  # 빈 설명이면 " — " 생략
        assert "엑셀 내보내기 —" not in text
