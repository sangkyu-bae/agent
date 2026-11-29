"""LangSmithRoundTracer — 회차 트리는 market-analysis 프로젝트 하나로 간다."""

from __future__ import annotations

import langsmith
import pytest
from src.infrastructure.langsmith.langsmith import make_agent_run_tracer
from src.infrastructure.market_analysis.adapters.round_tracer import (
    MARKET_ANALYSIS_PROJECT,
    LangSmithRoundTracer,
)


@pytest.fixture
def with_key(monkeypatch):
    monkeypatch.setenv("LANGCHAIN_API_KEY", "lsv2_dummy_key_for_test")
    monkeypatch.setattr(langsmith.Client, "create_run", lambda self, **kw: None)
    monkeypatch.setattr(langsmith.Client, "update_run", lambda self, *a, **kw: None)


def test_project_name():
    assert MARKET_ANALYSIS_PROJECT == "market-analysis"


async def test_agent_runs_inside_a_span_go_to_market_analysis(with_key):
    tracer = LangSmithRoundTracer()
    async with tracer.span("시장 분석 회차 #1 · 장중 10:05") as span:
        span.set_output({"ok": True})
        inner = make_agent_run_tracer("[시장 분석] 수급")
    assert inner.project_name == MARKET_ANALYSIS_PROJECT
