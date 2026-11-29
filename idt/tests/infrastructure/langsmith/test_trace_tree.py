"""trace_tree — 여러 에이전트 실행을 부모 트레이스 하나로 묶는다.

시장 분석 회차 하나가 에이전트별 프로젝트 7곳 이상에 흩어져 LangSmith 에서
따라가기 어려웠다 (2026-11-27). 부모를 열면 그 안의 에이전트 실행은
같은 프로젝트·같은 트리로 들어가야 한다 (자식이 다른 프로젝트면 트리가 끊긴다).
"""

from __future__ import annotations

import langsmith
import pytest
from langchain_core.runnables import RunnableLambda
from langchain_core.tracers.langchain import wait_for_all_tracers
from src.infrastructure.langsmith.langsmith import (
    make_agent_run_tracer,
    normalize_agent_project_name,
    trace_tree,
)

_DUMMY_KEY = "lsv2_dummy_key_for_test"


@pytest.fixture
def no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LANGCHAIN_API_KEY", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)


@pytest.fixture
def posted(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """네트워크 대신 생성 요청을 모은다."""
    monkeypatch.setenv("LANGCHAIN_API_KEY", _DUMMY_KEY)
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    monkeypatch.delenv("LANGCHAIN_TRACING_V2", raising=False)
    created: list[dict] = []
    monkeypatch.setattr(
        langsmith.Client, "create_run", lambda self, **kw: created.append(kw)
    )
    monkeypatch.setattr(langsmith.Client, "update_run", lambda self, *a, **kw: None)
    return created


def _project(run: dict) -> str | None:
    return run.get("session_name") or run.get("project_name")


async def test_without_key_body_runs_and_nothing_is_traced(no_key):
    ran = False
    async with trace_tree("회차", project="market-analysis") as span:
        span.set_output({"ok": True})  # 꺼져 있어도 호출할 수 있다
        ran = True
        tracer = make_agent_run_tracer("수급")
    assert ran and tracer is None


async def test_agent_run_inside_tree_goes_to_the_tree_project(posted):
    async with trace_tree("회차 #98", project="market-analysis"):
        tracer = make_agent_run_tracer("[시장 분석] 수급")
    assert tracer is not None and tracer.project_name == "market-analysis"


async def test_agent_run_outside_tree_keeps_its_own_project(posted):
    async with trace_tree("회차 #98", project="market-analysis"):
        pass
    tracer = make_agent_run_tracer("[시장 분석] 수급")
    assert tracer.project_name == normalize_agent_project_name("[시장 분석] 수급")


async def test_langchain_run_is_a_child_of_the_tree(posted):
    async with trace_tree("회차 #98", project="market-analysis"):
        async with trace_tree("인텔리안테크(189300)", project="market-analysis"):
            tracer = make_agent_run_tracer("[시장 분석] 수급")
            await RunnableLambda(lambda x: x).ainvoke(
                1, config={"callbacks": [tracer], "run_name": "[시장 분석] 수급"}
            )
    wait_for_all_tracers()
    by_name = {r["name"]: r for r in posted}
    root, stock = by_name["회차 #98"], by_name["인텔리안테크(189300)"]
    agent = by_name["[시장 분석] 수급"]
    assert root.get("parent_run_id") is None
    assert str(stock["parent_run_id"]) == str(root["id"])
    assert str(agent["parent_run_id"]) == str(stock["id"])
    assert {str(r["trace_id"]) for r in (root, stock, agent)} == {str(root["id"])}
    assert {_project(r) for r in (root, stock, agent)} == {"market-analysis"}


async def test_body_error_propagates(posted):
    with pytest.raises(ValueError):
        async with trace_tree("회차", project="market-analysis"):
            raise ValueError("boom")
    assert make_agent_run_tracer("수급").project_name != "market-analysis"
