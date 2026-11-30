"""기본 에이전트 부트스트랩 — 매핑 없는 역할만 만든다 (design
§5.1 POST /bootstrap-agents, Q6)."""

from __future__ import annotations

import dataclasses
from unittest.mock import MagicMock

import pytest
from src.application.market_analysis.bootstrap_agents import (
    BootstrapAgentsUseCase,
    BootstrapStatus,
    tool_ids_for,
)
from src.application.market_analysis.default_prompts import ROLE_TOOLS
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import AgentRole

from .fakes import FakeRoles

SETTING = dataclasses.replace(
    MarketAnalysisSetting.defaults(),
    kis_server_id="kis-1",
    dart_server_id="dart-1",
    perplexity_server_id=None,
)


class FakeSettings:
    def __init__(self, setting=SETTING):
        self.setting = setting

    async def get(self, request_id):
        return self.setting


class FakeCreator:
    def __init__(self, fail_names: set[str] | None = None):
        self.created: list[dict] = []
        self.fail_names = fail_names or set()

    async def create(
        self, *, name, system_prompt, tool_ids, owner_user_id, token_limit, request_id,
        reasoning_effort=None,
    ):
        self.created.append(
            {
                "name": name,
                "prompt": system_prompt,
                "tools": tool_ids,
                "owner": owner_user_id,
                "token_limit": token_limit,
                "reasoning_effort": reasoning_effort,
            }
        )
        if any(f in name for f in self.fail_names):
            return None, "tool catalog missing"
        return f"agent-{len(self.created)}", None


def _uc(roles, creator, setting=SETTING):
    return BootstrapAgentsUseCase(
        roles=roles, creator=creator, settings=FakeSettings(setting), logger=MagicMock()
    )


async def test_creates_every_role_when_nothing_mapped():
    roles, creator = FakeRoles({}), FakeCreator()
    items = await _uc(roles, creator).execute(owner_user_id="7", request_id="r")
    assert len(items) == len(AgentRole)
    assert all(i.status is BootstrapStatus.CREATED for i in items)
    assert set(roles.mapping) == set(AgentRole)
    assert all(c["owner"] == "7" for c in creator.created)
    assert all(c["name"].startswith("[시장 분석] ") for c in creator.created)


async def test_keeps_existing_mappings():
    roles = FakeRoles({AgentRole.BUY_JUDGE: "mine"})
    creator = FakeCreator()
    items = await _uc(roles, creator).execute(owner_user_id="7", request_id="r")
    kept = [i for i in items if i.status is BootstrapStatus.KEPT]
    assert [(i.role, i.agent_id) for i in kept] == [(AgentRole.BUY_JUDGE, "mine")]
    assert roles.mapping[AgentRole.BUY_JUDGE] == "mine"
    assert len(creator.created) == len(AgentRole) - 1


async def test_tool_ids_use_configured_servers_and_skip_missing_ones():
    roles, creator = FakeRoles({}), FakeCreator()
    await _uc(roles, creator).execute(owner_user_id="7", request_id="r")
    by_name = {c["name"]: c for c in creator.created}
    assert by_name["[시장 분석] 매도 판단"]["tools"] == [
        "mcp:kis-1:get_quote",
        "mcp:kis-1:compute_indicators",
    ]
    # reference-direct-answer FR-10: 섹션 근거는 prefetch — 섹션 에이전트는 도구 없음
    assert by_name["[시장 분석] 기술적 분석"]["tools"] == []
    assert by_name["[시장 분석] 투자 시나리오"]["tools"] == []
    for c in creator.created:
        assert not any("order" in t for t in c["tools"])


def test_tool_ids_skip_unconfigured_server(monkeypatch):
    """설정에 없는 서버(Perplexity)의 도구는 빼고, Tavily 는 내장 도구 ID 로 붙인다."""
    monkeypatch.setitem(
        ROLE_TOOLS,
        AgentRole.SECTION_COMPANY,
        (
            (ToolSource.DART, "find_corp"),
            (ToolSource.PERPLEXITY, "research"),
            (ToolSource.TAVILY, "tavily_search"),
        ),
    )
    assert tool_ids_for(AgentRole.SECTION_COMPANY, SETTING) == [
        "mcp:dart-1:find_corp",
        "tavily_search",
    ]


async def test_failures_are_reported_per_role_and_not_mapped():
    roles, creator = FakeRoles({}), FakeCreator(fail_names={"재무"})
    items = await _uc(roles, creator).execute(owner_user_id="7", request_id="r")
    failed = [i for i in items if i.status is BootstrapStatus.FAILED]
    assert [i.role for i in failed] == [AgentRole.SECTION_FINANCIAL]
    assert failed[0].error == "tool catalog missing"
    assert AgentRole.SECTION_FINANCIAL not in roles.mapping


async def test_second_run_is_idempotent():
    roles, creator = FakeRoles({}), FakeCreator()
    uc = _uc(roles, creator)
    await uc.execute(owner_user_id="7", request_id="r")
    items = await uc.execute(owner_user_id="7", request_id="r")
    assert all(i.status is BootstrapStatus.KEPT for i in items)
    assert len(creator.created) == len(AgentRole)


async def test_requires_owner():
    with pytest.raises(ValueError):
        await _uc(FakeRoles({}), FakeCreator()).execute(
            owner_user_id="", request_id="r"
        )


async def test_role_default_reasoning_efforts():
    """agent-reasoning-effort FR-11: 섹션·요약 low, 판단·시나리오·복기 medium."""
    from src.application.market_analysis.default_prompts import ROLE_REASONING_EFFORTS
    from src.domain.market_analysis.value_objects import AgentRole

    for role in AgentRole.section_roles():
        assert ROLE_REASONING_EFFORTS[role] == "low"
    assert ROLE_REASONING_EFFORTS[AgentRole.SUMMARY] == "low"
    for role in (AgentRole.STRATEGY, AgentRole.BUY_JUDGE, AgentRole.SELL_JUDGE,
                 AgentRole.JOURNAL):
        assert ROLE_REASONING_EFFORTS[role] == "medium"
    assert set(ROLE_REASONING_EFFORTS) == set(AgentRole)


async def test_bootstrap_passes_role_effort_to_creator():
    from src.application.market_analysis.default_prompts import ROLE_NAMES
    from src.domain.market_analysis.value_objects import AgentRole

    creator = FakeCreator()
    await _uc(FakeRoles({}), creator).execute(owner_user_id="7", request_id="r")
    by_name = {c["name"]: c["reasoning_effort"] for c in creator.created}
    assert by_name[f"[시장 분석] {ROLE_NAMES[AgentRole.SECTION_FLOW]}"] == "low"
    assert by_name[f"[시장 분석] {ROLE_NAMES[AgentRole.BUY_JUDGE]}"] == "medium"


async def test_a12_only_the_new_brief_role_is_created_for_old_installs():
    """macro-sector-brief §11 — 기존 11개 매핑은 두고 market_brief 만 만든다."""
    mapped = {role: f"old-{role.value}" for role in AgentRole}
    del mapped[AgentRole.MARKET_BRIEF]
    roles, creator = FakeRoles(dict(mapped)), FakeCreator()
    items = await _uc(roles, creator).execute(owner_user_id="7", request_id="r")
    created = [i.role for i in items if i.status is BootstrapStatus.CREATED]
    assert created == [AgentRole.MARKET_BRIEF]
    assert all(roles.mapping[r] == a for r, a in mapped.items())
