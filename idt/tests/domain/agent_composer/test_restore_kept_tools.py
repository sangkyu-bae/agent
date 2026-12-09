"""Fix 탭 도구 유실 보정 정책 — wizard-tool-dependencies Design §3.1 (T-12~T-14)."""
from src.domain.agent_composer.policies import ComposePolicy


class TestRemovalIntent:
    def test_detects_removal_words(self):
        for text in ("엑셀 도구는 빼줘", "검색 제거해", "삭제해 줘", "없애줘",
                     "지워줘", "please remove search"):
            assert ComposePolicy.has_removal_intent(text), text

    def test_plain_edit_request_has_no_intent(self):
        assert not ComposePolicy.has_removal_intent(
            "도구는 그대로 두고 프롬프트만 간결하게")
        assert not ComposePolicy.has_removal_intent("")


class TestFindLostTools:
    def test_lost_in_candidate_notation_keeps_order(self):
        lost = ComposePolicy.find_lost_tools(
            ["internal:excel_export", "mcp:s:get_quote", "tavily_search"],
            ["tavily_search"],
        )
        assert lost == ["excel_export", "mcp:s:get_quote"]

    def test_nothing_lost(self):
        assert ComposePolicy.find_lost_tools(
            ["internal:excel_export"], ["excel_export"]) == []

    def test_duplicates_collapsed(self):
        assert ComposePolicy.find_lost_tools(
            ["excel_export", "internal:excel_export"], []) == ["excel_export"]
