"""PlatformAgentPromptWriter — 플랫폼 UpdateAgentUseCase 로 지침만 교체.

ma-judgement-criteria design §4.2 (기본 지침으로 바꾸기). 모델·도구는 보내지 않는다.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import MagicMock

import pytest
from src.infrastructure.market_analysis.adapters.agent_creator import (
    PlatformAgentPromptWriter,
)


class FakeUpdateUseCase:
    def __init__(self, fail: Exception | None = None):
        self.calls: list[tuple] = []
        self.fail = fail

    async def execute(self, agent_id, request, request_id, **kwargs):
        self.calls.append((agent_id, request, kwargs))
        if self.fail:
            raise self.fail


def _writer(uc):
    class Session:
        @asynccontextmanager
        async def begin(self):
            yield self

    @asynccontextmanager
    async def sf():
        yield Session()

    return PlatformAgentPromptWriter(
        session_factory=sf, update_uc_builder=lambda s: uc, logger=MagicMock()
    )


async def test_only_the_system_prompt_is_sent():
    uc = FakeUpdateUseCase()
    await _writer(uc).replace_prompt(
        agent_id="a1", system_prompt="새 지침", request_id="r"
    )
    ((agent_id, request, kwargs),) = uc.calls
    assert agent_id == "a1" and request.system_prompt == "새 지침"
    sent = request.model_dump(exclude_none=True)
    assert sent == {"system_prompt": "새 지침"}
    assert kwargs == {}  # 권한은 라우터(MANAGE)가 본다 — 소유자 검사 생략


async def test_failures_propagate():
    uc = FakeUpdateUseCase(fail=ValueError("에이전트를 찾을 수 없습니다"))
    with pytest.raises(ValueError):
        await _writer(uc).replace_prompt(
            agent_id="gone", system_prompt="x", request_id="r"
        )
