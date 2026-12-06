"""ComposePolicy 내부 도구 표기 정규화 — builder-doc-type-guard Design §2.1 (Fix 탭).

폼은 카탈로그 표기(`internal:x`)를 보내고 composer 후보는 접두사 없는 `x`다.
LLM 이 현재 설정의 표기를 그대로 돌려주면 drop_unknown_tools 가 지웠다
(H1, 실LLM 3/3 재현).
"""
from src.domain.agent_builder.schemas import WorkerDefinition
from src.domain.agent_composer.policies import ComposePolicy


def _worker(tool_id: str) -> WorkerDefinition:
    return WorkerDefinition(
        tool_id=tool_id, worker_id=f"w_{tool_id}", description="d", sort_order=0
    )


class TestToCandidateToolId:
    def test_strips_internal_prefix(self):
        assert ComposePolicy.to_candidate_tool_id("internal:document_generator") == (
            "document_generator"
        )

    def test_keeps_bare_and_mcp_ids(self):
        assert ComposePolicy.to_candidate_tool_id("tavily_search") == "tavily_search"
        assert ComposePolicy.to_candidate_tool_id("mcp:srv:fetch") == "mcp:srv:fetch"
        assert ComposePolicy.to_candidate_tool_id("mcp_srv") == "mcp_srv"


class TestNormalizeInternalIds:
    def test_internal_prefixed_worker_mapped_to_candidate(self):
        workers = [_worker("internal:document_generator"), _worker("mcp:s:t")]
        changed = ComposePolicy.normalize_internal_ids(
            workers, {"document_generator", "mcp:s:t"}
        )
        assert [w.tool_id for w in workers] == ["document_generator", "mcp:s:t"]
        assert changed is True

    def test_unknown_internal_id_left_for_drop(self):
        """후보에 없는 내부 도구는 그대로 두어 기존 drop 규칙이 제외한다."""
        workers = [_worker("internal:no_such_tool")]
        changed = ComposePolicy.normalize_internal_ids(workers, {"document_generator"})
        assert workers[0].tool_id == "internal:no_such_tool"
        assert changed is False

    def test_no_change_when_already_bare(self):
        workers = [_worker("document_generator")]
        changed = ComposePolicy.normalize_internal_ids(workers, {"document_generator"})
        assert changed is False
