"""windows-desktop-agent 조립. Design Ref: §9.1 — firewall_admin_di 선례.

main.py 는 wire_desktop_agent(app) 과 LOG_EXCLUDED_PREFIXES 만 안다. 이 모듈을 떼려면
main.py 의 두 줄과 config 의 desktop_agent_* 설정을 지운다(tests/contracts 로 고정).
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.routes import desktop_agent_router
from src.application.desktop_agent.interpret_use_case import InterpretUseCase, LlmPolicy
from src.application.desktop_agent.procedure_use_case import ProcedureUseCase
from src.application.desktop_agent.run_use_case import RunUseCase
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.infrastructure.desktop_agent.llm_interpreter import LangChainLlmConnector
from src.infrastructure.desktop_agent.procedure_repository import ProcedureRepository
from src.infrastructure.desktop_agent.run_repository import RunRepository
from src.infrastructure.llm.llm_factory import LLMFactory
from src.infrastructure.llm_model.llm_model_repository import LlmModelRepository
from src.infrastructure.logging import StructuredLogger
from src.infrastructure.persistence.database import get_session

# §7.2 — 모듈이 꺼져 있어도 적용한다. 앱이 잘못 보낸 요청문(404)도 기록하지 않기 위해서다.
LOG_EXCLUDED_PREFIXES = (desktop_agent_router.PREFIX,)


def wire_desktop_agent(
    app: FastAPI, settings: Any = None, logger: LoggerInterface | None = None
) -> bool:
    """켜져 있을 때만 라우터를 등록한다. 꺼져 있으면 모든 경로가 404 다."""
    if settings is None:
        from src.config import settings as app_settings

        settings = app_settings
    if not settings.desktop_agent_enabled:
        return False
    logger = logger or StructuredLogger("desktop_agent")
    policy = LlmPolicy(
        model_id=settings.desktop_agent_llm_model_id.strip(),
        internal_hosts=_split(settings.desktop_agent_internal_llm_hosts.lower()),
        test_devices=_split(settings.desktop_agent_external_llm_test_devices),
    )
    connector = LangChainLlmConnector(
        LLMFactory(
            anthropic_default_max_output_tokens=settings.anthropic_default_max_output_tokens
        )
    )
    overrides = app.dependency_overrides
    overrides[desktop_agent_router.get_procedure_use_case] = _procedure_use_case
    overrides[desktop_agent_router.get_run_use_case] = _run_use_case
    overrides[desktop_agent_router.get_interpret_use_case] = _interpret_factory(
        policy, connector, logger
    )
    app.include_router(desktop_agent_router.router)
    logger.info(
        "desktop_agent enabled",
        model_id=policy.model_id,
        internal_hosts=sorted(policy.internal_hosts),
        external_test_devices=len(policy.test_devices),
    )
    return True


def _split(value: str) -> frozenset[str]:
    return frozenset(v.strip() for v in value.split(",") if v.strip())


async def _procedure_use_case(
    session: AsyncSession = Depends(get_session),
) -> ProcedureUseCase:
    return ProcedureUseCase(ProcedureRepository(session))


async def _run_use_case(
    # 응답을 보내기 전에 커밋한다. 기본값은 응답 뒤라서, 커밋이 실패해도 앱이 조작을 시작한다.
    session: AsyncSession = Depends(get_session, scope="function"),
) -> RunUseCase:
    return RunUseCase(RunRepository(session), ProcedureRepository(session))


def _interpret_factory(
    policy: LlmPolicy, connector: LangChainLlmConnector, logger: LoggerInterface
):
    async def factory(session: AsyncSession = Depends(get_session)) -> InterpretUseCase:
        return InterpretUseCase(
            procedures=ProcedureRepository(session),
            runs=RunRepository(session),
            llm_models=LlmModelRepository(session, logger),
            connector=connector,
            policy=policy,
            logger=logger,
        )

    return factory
