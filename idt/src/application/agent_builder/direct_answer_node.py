"""직답 노드 — 참고 자료를 다 받은 내부 호출을 supervisor 없이 지침으로 바로 답한다.

Design Ref: reference-direct-answer §2.1·§2.2 (C안 — compile 조기 분기).
- 2026-11-30 실측: 시장 분석 역할 런의 90~100% 가 워커 0회 FINISH 였고, 답은 범용
  final_answer 가 '(수집된 결과 없음)' 폴백 블록을 보고 썼다.
  이 노드는 그 경로를 대신한다
- 프롬프트: 에이전트 지침(system) + 대화(마지막 사용자 메시지에 참고 자료가 붙어 있다)
- 근거 판정: 참고 자료를 앞에, 지침을 뒤에 둔다 — 판정 입력 상한은 앞에서부터 남는다
- 생성·판정은 호출자(WorkflowCompiler._generate_final_answer)를 주입받아 재사용한다
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from src.application.agent_builder.message_content import message_text
from src.application.agent_builder.message_normalization import ensure_user_tail
from src.application.agent_builder.reference_context import REFERENCE_HEADER
from src.application.agent_builder.search_pipeline import latest_user_question
from src.application.agent_builder.supervisor_nodes import _set_purpose_if_context
from src.application.agent_run.step_tracking import (
    _OUTPUT_SUMMARY_MAX_CHARS,
    STEP_OUTPUT_SUMMARY_KEY,
    _summarize_state_output,
)
from src.domain.agent_run.value_objects import RunPurpose
from src.domain.hallucination.grounding_outcome import GroundingOutcome
from src.domain.logging.interfaces.logger_interface import LoggerInterface

DIRECT_ANSWER_NODE = "direct_answer"
# 근거 판정 재작성 횟수 — 0 이면 판정 1회 후 근거 없는 문장만 지운다(코드 펜스 보호)
DIRECT_ANSWER_GROUNDING_RETRIES = 0
_TAIL_INSTRUCTION = "지침과 참고 자료로 요청에 답하세요."

GenerateAnswer = Callable[
    [Any, list, str, str], Awaitable[tuple[Any, GroundingOutcome]]
]
"""(llm, llm_messages, sources, question) → (AIMessage, 판정 결과)."""


def direct_question(messages: list) -> str:
    """판정용 질문 — 마지막 사용자 메시지에서 참고 자료 앞부분만."""
    return latest_user_question(messages).split(REFERENCE_HEADER, 1)[0].strip()


def build_direct_sources(system_prompt: str, messages: list) -> str:
    """판정 근거 — 대화(참고 자료 포함) 먼저, 에이전트 지침 나중."""
    conversation = [c for c in (message_text(m) for m in messages) if c.strip()]
    return "\n\n".join([*conversation, system_prompt])


def create_direct_answer_node(
    *,
    llm: Any,
    system_prompt: str,
    generate_answer: GenerateAnswer,
    logger: LoggerInterface,
    corpus_max_chars: int | None = None,
):
    async def direct_answer_node(state: dict) -> dict:
        # Plan SC: SC-8 — 답변 호출을 supervisor 로 기록하지 않는다
        _set_purpose_if_context(RunPurpose.FINAL_ANSWER)
        messages = state["messages"]
        sources = build_direct_sources(system_prompt, messages)
        _log_inputs(logger, messages, sources, corpus_max_chars)
        llm_messages = [
            {"role": "system", "content": system_prompt},
            *ensure_user_tail(messages, instruction=_TAIL_INSTRUCTION),
        ]
        response, outcome = await generate_answer(
            llm, llm_messages, sources, direct_question(messages)
        )
        out = {
            "messages": [response],
            "last_worker_id": DIRECT_ANSWER_NODE,
            "token_usage": state["token_usage"] + len(message_text(response)) // 4,
        }
        # direct-answer-grounding-policy FR-05: 판정 결과를 step 요약 앞줄에 —
        # 요약은 1024자에서 잘리므로 앞에 둬야 남는다.
        out[STEP_OUTPUT_SUMMARY_KEY] = _step_summary(outcome, out)
        return out

    return direct_answer_node


def _step_summary(outcome: GroundingOutcome, out: dict) -> str:
    body = _summarize_state_output(out) or ""
    return f"{outcome.render()} | {body}"[:_OUTPUT_SUMMARY_MAX_CHARS]


def _log_inputs(
    logger: LoggerInterface, messages: list, sources: str, limit: int | None
) -> None:
    if REFERENCE_HEADER not in latest_user_question(messages):
        # Design §6: 시장 분석은 항상 참고 자료를 넘긴다 — 정상 경로가 아니다
        logger.warning("direct_answer without reference context")
    if limit is not None and len(sources) > limit:
        logger.info(
            "direct_answer grounding corpus truncated",
            sources_chars=len(sources),
            limit=limit,
        )
