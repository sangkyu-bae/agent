"""RoundTracer 의 LangSmith 구현 — 회차 하나를 market-analysis 프로젝트의 트리 하나로.

회차 안의 에이전트 실행(섹션·전략·요약·매수·매도 판단)은 에이전트별 프로젝트
대신 이 프로젝트로 간다 — 부모와 같은 프로젝트여야 한 트리로 보인다.
API 키가 없으면 아무것도 기록하지 않는다 (trace_tree 와 같다).
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Any

from src.infrastructure.langsmith.langsmith import TraceSpan, trace_tree

MARKET_ANALYSIS_PROJECT = "market-analysis"


class LangSmithRoundTracer:
    def __init__(self, project: str = MARKET_ANALYSIS_PROJECT) -> None:
        self._project = project

    def span(
        self,
        name: str,
        *,
        run_type: str = "chain",
        inputs: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AbstractAsyncContextManager[TraceSpan]:
        return trace_tree(
            name,
            project=self._project,
            run_type=run_type,
            inputs=inputs,
            metadata=metadata,
            tags=[MARKET_ANALYSIS_PROJECT],
        )
