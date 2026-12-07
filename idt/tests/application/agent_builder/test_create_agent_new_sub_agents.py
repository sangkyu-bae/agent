"""CreateAgentUseCase new_sub_agents.

wizard-role-subagents Design §3.4, §8.3 (C-1~C-4).
"""

from unittest.mock import AsyncMock, MagicMock

import pytest
from src.application.agent_builder.create_agent_use_case import CreateAgentUseCase
from src.application.agent_builder.schemas import (
    CreateAgentRequest,
    NewSubAgentRequest,
    SubAgentConfigRequest,
)

from tests.application.agent_builder.test_create_agent_use_case import (
    PROMPT,
    _make_default_llm_model,
    _make_sub_agent,
)


class _MemoryRepo:
    """저장한 에이전트를 기억하는 가짜 저장소 — 부모가 하위를 다시 조회한다."""

    def __init__(self, fail_on_name: str | None = None, existing=()):
        self.saved: dict = {a.id: a for a in existing}
        self.save_order: list[str] = []
        self.fail_on_name = fail_on_name

    async def save(self, agent, request_id):
        if self.fail_on_name and agent.name == self.fail_on_name:
            raise ValueError("저장 실패(주입)")
        self.saved[agent.id] = agent
        self.save_order.append(agent.name)
        return agent

    async def find_by_id(self, agent_id, request_id=None):
        return self.saved.get(agent_id)


def _use_case(repo: _MemoryRepo) -> CreateAgentUseCase:
    llm_repo = MagicMock()
    model = _make_default_llm_model()
    llm_repo.find_by_id = AsyncMock(return_value=model)
    llm_repo.find_default = AsyncMock(return_value=model)
    perm_repo = MagicMock()
    perm_repo.find_by_collection_name = AsyncMock(return_value=None)
    return CreateAgentUseCase(
        repository=repo,
        llm_model_repository=llm_repo,
        perm_repo=perm_repo,
        logger=MagicMock(),
        subscription_repo=MagicMock(),
    )


def _new(name, tools=("internal:tavily_search",), prompt="하위 지침"):
    return NewSubAgentRequest(
        name=name,
        description=f"{name} 설명",
        system_prompt=prompt,
        tool_ids=list(tools),
    )


def _request(**kw) -> CreateAgentRequest:
    base = dict(
        user_request="투자 보고서",
        name="투자 보고서",
        user_id="user-1",
        system_prompt=PROMPT,
        tool_ids=["internal:excel_export"],
    )
    return CreateAgentRequest(**{**base, **kw})


class TestNewSubAgents:
    @pytest.mark.asyncio
    async def test_c1_children_created_first_and_referenced(self):
        repo = _MemoryRepo()
        result = await _use_case(repo).execute(
            _request(new_sub_agents=[_new("공시 담당"), _new("시세 담당")]),
            "req",
        )
        assert repo.save_order == [
            "투자 보고서 · 공시 담당",
            "투자 보고서 · 시세 담당",
            "투자 보고서",
        ]
        children = [a for a in repo.saved.values() if a.name != "투자 보고서"]
        assert all(
            c.visibility == "private" and c.user_id == "user-1" for c in children
        )
        assert all(c.system_prompt == "하위 지침" for c in children)
        assert all(
            [w.tool_id for w in c.workers if w.worker_type == "tool"]
            == ["tavily_search"]
            for c in children
        )
        refs = [w.ref_agent_id for w in result.workers if w.worker_type == "sub_agent"]
        assert sorted(refs) == sorted(c.id for c in children)
        descriptions = {
            w.description for w in result.workers if w.worker_type == "sub_agent"
        }
        assert descriptions == {"공시 담당 설명", "시세 담당 설명"}
        assert result.has_sub_agents is True

    @pytest.mark.asyncio
    async def test_c2_over_limit_blocked_before_any_save(self):
        existing = [_make_sub_agent(f"s{i}", user_id="user-1") for i in range(2)]
        repo = _MemoryRepo(existing=existing)
        request = _request(
            sub_agent_configs=[
                SubAgentConfigRequest(ref_agent_id=a.id) for a in existing
            ],
            new_sub_agents=[_new("a"), _new("b")],
        )
        with pytest.raises(ValueError, match="최대 3개"):
            await _use_case(repo).execute(request, "req")
        assert repo.save_order == []

    @pytest.mark.asyncio
    async def test_c3_child_failure_propagates(self):
        repo = _MemoryRepo(fail_on_name="투자 보고서 · 시세 담당")
        with pytest.raises(ValueError, match="저장 실패"):
            await _use_case(repo).execute(
                _request(new_sub_agents=[_new("공시 담당"), _new("시세 담당")]),
                "req",
            )
        # 부모는 저장되지 않는다(트랜잭션 롤백은 API 테스트 T-1 이 확인)
        assert "투자 보고서" not in repo.save_order

    @pytest.mark.asyncio
    async def test_c4_without_field_behaves_as_before(self):
        repo = _MemoryRepo()
        result = await _use_case(repo).execute(_request(), "req")
        assert repo.save_order == ["투자 보고서"]
        assert result.has_sub_agents is False

    @pytest.mark.asyncio
    async def test_child_name_clamped_to_200(self):
        repo = _MemoryRepo()
        await _use_case(repo).execute(
            _request(name="가" * 195, new_sub_agents=[_new("공시"), _new("시세")]),
            "req",
        )
        assert all(len(n) <= 200 for n in repo.save_order)
