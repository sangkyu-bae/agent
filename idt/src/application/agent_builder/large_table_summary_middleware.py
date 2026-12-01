"""react 워커 도구 결과의 큰 표를 LLM용 요약으로 바꾸는 미들웨어.

Design Ref: agent-stream-noise-fix §4.3 — 2026-12-01 화면 시연에서 원장 조회 워커
LLM이 358행을 답변에 다시 옮겨 써 채팅 스트림이 길어지고 출력 12k 토큰을 썼다.

- 체인 맨 끝(승인 게이트 뒤)에 둔다: 도구에 가장 가까워 원문을 받고, 바깥
  미들웨어(PII)와 워커 LLM은 요약본을 본다.
- content = 요약본, additional_kwargs[TOOL_RAW_TEXT_KEY] = 원문. artifact는 그대로.
- tool trace(UsageCallback.on_tool_end)는 도구 실행 안쪽에서 기록되므로 원문을 본다.
- 요약이 실패하면 원래 결과를 그대로 돌려준다(워커 흐름 비중단, §6 E-1).
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage

from src.application.agent_builder.message_content import message_text
from src.application.agent_builder.tool_result_raw import TOOL_RAW_TEXT_KEY
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.tabular_source.table_summary_policy import (
    TableSummaryPolicy,
    summarize_large_tables,
)


class LargeTableSummaryMiddleware(AgentMiddleware):
    def __init__(self, policy: TableSummaryPolicy, logger: LoggerInterface) -> None:
        super().__init__()
        self._policy = policy
        self._logger = logger

    def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        return self._shape(handler(request), request)

    async def awrap_tool_call(
        self, request: Any, handler: Callable[[Any], Any],
    ) -> Any:
        return self._shape(await handler(request), request)

    def _shape(self, result: Any, request: Any) -> Any:
        if not _is_plain_tool_result(result):
            return result
        try:
            text = message_text(result)
            summary = summarize_large_tables(text, self._policy)
        except Exception as e:  # noqa: BLE001 — 보조 단계, 워커 흐름 비중단
            self._logger.warning(
                "large table summary failed, keeping original",
                tool=_tool_name(request, result), exception=e,
            )
            return result
        if not summary.summarized:
            return result
        self._logger.info(
            "tool result tables summarized",
            tool=_tool_name(request, result), tables=summary.tables,
            rows_total=summary.rows_total,
            chars_before=len(text), chars_after=len(summary.text),
        )
        return result.model_copy(update={
            "content": summary.text,
            "additional_kwargs": {
                **(result.additional_kwargs or {}), TOOL_RAW_TEXT_KEY: text,
            },
        })


def _is_plain_tool_result(result: Any) -> bool:
    """요약 대상: 정상 ToolMessage이고 아직 원문을 보관하지 않은 것."""
    if not isinstance(result, ToolMessage) or result.status == "error":
        return False
    return TOOL_RAW_TEXT_KEY not in (result.additional_kwargs or {})


def _tool_name(request: Any, result: ToolMessage) -> str:
    call = getattr(request, "tool_call", None) or {}
    return call.get("name") or result.name or "tool"
