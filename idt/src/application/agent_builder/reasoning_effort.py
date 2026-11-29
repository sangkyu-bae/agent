"""실행 시점 추론 강도 해석 (최상위 실행·서브 에이전트·승인 재개 공용).

Design Ref: agent-reasoning-effort §2.2 — 덮어쓰기 → 저장값 → 없음 순서로 정하고,
실행 모델이 받지 않는 값은 실패시키지 않고 버린 뒤 경고 로그를 남긴다.
"""
from typing import Any

from src.domain.llm.reasoning_effort_policy import (
    resolve_effective_effort,
    supported_reasoning_efforts,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface


def resolve_run_effort(
    override: str | None,
    stored: str | None,
    llm_model: Any,
    logger: LoggerInterface,
    request_id: str,
) -> str | None:
    """실행 모델 기준 최종 effort. 버린 값은 경고 로그로 남긴다."""
    if override is None and stored is None:
        return None
    supported = supported_reasoning_efforts(
        llm_model.provider, llm_model.model_name, getattr(llm_model, "base_url", None),
    )
    result = resolve_effective_effort(override, stored, supported)
    if result.dropped_override is not None:
        logger.warning(
            "reasoning effort override ignored",
            request_id=request_id, model_name=llm_model.model_name,
            effort=result.dropped_override, supported=list(supported),
        )
    if result.dropped_stored is not None:
        logger.warning(
            "stored reasoning effort ignored",
            request_id=request_id, model_name=llm_model.model_name,
            effort=result.dropped_stored, supported=list(supported),
        )
    return result.effort
