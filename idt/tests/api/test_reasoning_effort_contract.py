"""agent-reasoning-effort §4.2 — 스키마 값 집합·422 응답 형태 계약."""
from typing import get_args

from src.api.routes.agent_builder_router import reasoning_effort_http_exception
from src.application.agent_builder.schemas import (
    ReasoningEffortValue,
    UpdateAgentRequest,
)
from src.domain.llm.reasoning_effort_policy import (
    REASONING_EFFORT_VALUES,
    ReasoningEffortNotSupportedError,
)


def test_schema_literal_matches_domain_values():
    assert get_args(ReasoningEffortValue) == REASONING_EFFORT_VALUES


def test_http_422_detail_carries_supported_levels():
    exc = reasoning_effort_http_exception(
        ReasoningEffortNotSupportedError("xhigh", "claude-sonnet-4-6", ("low", "max"))
    )
    assert exc.status_code == 422
    assert exc.detail["code"] == "REASONING_EFFORT_NOT_SUPPORTED"
    assert exc.detail["supported"] == ["low", "max"]


def test_update_request_distinguishes_omitted_and_null():
    assert "reasoning_effort" not in UpdateAgentRequest(name="x").model_fields_set
    explicit = UpdateAgentRequest.model_validate({"reasoning_effort": None})
    assert "reasoning_effort" in explicit.model_fields_set
