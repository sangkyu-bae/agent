"""빌더 에이전트 생성 어댑터 (application.ports.AgentCreator 구현).

Design Ref: stock-analysis-agents §5.1 bootstrap,
Plan Q6. 플랫폼 `CreateAgentUseCase` 를 그대로 쓴다 —
지침은 넘긴 그대로 저장된다(LLM 재생성 없음,
create_agent_use_case Step "system_prompt").
- 공개 범위 private, 모델은 플랫폼 기본(None).
빌트인 도구는 관리자 카탈로그 설정대로 붙는다
- 실패는 (None, 사유) 로 돌려준다 — 한 역할 실패가 나머지 생성을 막지 않는다
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.application.agent_builder.schemas import (
    CreateAgentRequest,
    UpdateAgentRequest,
)
from src.domain.llm.reasoning_effort_policy import ReasoningEffortNotSupportedError
from src.domain.logging.interfaces.logger_interface import LoggerInterface

_USER_REQUEST = "시장 분석 모듈 기본 에이전트 — {name}"


class PlatformAgentCreator:
    def __init__(
        self,
        *,
        session_factory: Callable[[], Any],
        create_uc_builder: Callable[[Any], Any],
        viewer_role: str,
        logger: LoggerInterface,
    ) -> None:
        self._sf = session_factory
        self._builder = create_uc_builder
        self._viewer_role = viewer_role
        self._logger = logger

    async def create(
        self,
        *,
        name: str,
        system_prompt: str,
        tool_ids: list[str],
        owner_user_id: str,
        token_limit: int,
        request_id: str,
        reasoning_effort: str | None = None,
    ) -> tuple[str | None, str | None]:
        try:
            return await self._create_once(
                name, system_prompt, tool_ids, owner_user_id, token_limit,
                request_id, reasoning_effort,
            )
        except ReasoningEffortNotSupportedError:
            # agent-reasoning-effort FR-11: 기본 모델이 받지 않으면 effort 없이 만든다
            self._logger.warning(
                "market_analysis agent effort not supported — created without it",
                request_id=request_id, name=name, effort=reasoning_effort,
            )
            return await self._create_once(
                name, system_prompt, tool_ids, owner_user_id, token_limit,
                request_id, None,
            )

    async def _create_once(
        self,
        name: str,
        system_prompt: str,
        tool_ids: list[str],
        owner_user_id: str,
        token_limit: int,
        request_id: str,
        reasoning_effort: str | None,
    ) -> tuple[str | None, str | None]:
        """한 번 만든다. effort 미지원은 호출자가 재시도하도록 올려 보낸다."""
        request = CreateAgentRequest(
            user_request=_USER_REQUEST.format(name=name)[:1000],
            name=name,
            user_id=owner_user_id,
            llm_model_id=None,
            visibility="private",
            token_limit=token_limit,
            tool_ids=list(tool_ids) or None,
            system_prompt=system_prompt,
            reasoning_effort=reasoning_effort,
        )
        try:
            async with self._sf() as session:
                async with session.begin():
                    response = await self._builder(session).execute(
                        request, request_id, viewer_role=self._viewer_role
                    )
        except ReasoningEffortNotSupportedError:
            # 호출자(create)가 effort 없이 다시 시도한다 — 아래 일반 실패로 삼키지 않음
            raise
        except Exception as e:  # noqa: BLE001 — 역할 하나의 실패는 결과로 돌려준다
            self._logger.warning(
                "market_analysis agent create failed",
                exception=e,
                request_id=request_id,
                name=name,
            )
            return None, str(e)[:300]
        return str(response.agent_id), None


class PlatformAgentPromptWriter:
    """application.ports.AgentPromptWriter — 플랫폼 UpdateAgentUseCase 로 지침만 교체.

    ma-judgement-criteria §4.2. system_prompt 외 필드는 None(변경 안 함)으로 둔다.
    소유자 검사(viewer_user_id)는 넘기지 않는다 — manage 권한은 라우터가 본다.
    실패(에이전트 없음 등)는 ValueError 로 그대로 올린다.
    """

    def __init__(
        self,
        *,
        session_factory: Callable[[], Any],
        update_uc_builder: Callable[[Any], Any],
        logger: LoggerInterface,
    ) -> None:
        self._sf = session_factory
        self._builder = update_uc_builder
        self._logger = logger

    async def replace_prompt(
        self, *, agent_id: str, system_prompt: str, request_id: str
    ) -> None:
        request = UpdateAgentRequest(system_prompt=system_prompt)
        async with self._sf() as session:
            async with session.begin():
                await self._builder(session).execute(agent_id, request, request_id)
