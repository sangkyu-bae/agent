"""PipelineTrace 단위 테스트 — pipeline-trace-tree Design §8.2 (T-01~T-07, T-09)."""
import asyncio

import langsmith
import pytest
from langchain_core.runnables import RunnableLambda
from langsmith.run_helpers import get_current_run_tree
from langsmith.run_trees import RunTree

from src.infrastructure.langsmith import pipeline_trace
from src.infrastructure.langsmith.langsmith import PIPELINE_PROJECT_NAME
from src.infrastructure.langsmith.pipeline_trace import PipelineTrace
from tests.infrastructure.langsmith import recorder as rec

_WIZARD_ID = "7a0f6d5e-1c1b-4a57-9d0e-2f3f0f6f1a11"
_SECRET = "SECRET-USER-TEXT"


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> rec.RunRecorder:
    return rec.install(monkeypatch)


def _open(**overrides) -> PipelineTrace:
    base = dict(
        request_id="req-1", round_=0, stop_after="tools",
        inputs={"request_length": 12}, wizard_id=None,
    )
    return PipelineTrace.open(**{**base, **overrides})


async def _llm(name: str = "llm"):
    return await RunnableLambda(lambda x: x).with_config(run_name=name).ainvoke(1)


def _close(trace: PipelineTrace) -> None:
    trace.close(status="tools_proposed", steps=[])


def _raise(*args, **kwargs):
    raise RuntimeError("langsmith unavailable")


async def test_without_key_nothing_is_sent(runs, monkeypatch):
    monkeypatch.delenv("LANGCHAIN_API_KEY", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    trace, result = _open(), None
    with trace.stage("intent") as span:
        result = await _llm()
        span.finish(status="ok", reason=None, elapsed_ms=1)
    _close(trace)
    assert result == 1
    assert runs.names() == [] and runs.updated == []


async def test_stage_and_llm_calls_form_one_tree(runs):
    trace = _open()
    with trace.stage("intent") as span:
        await _llm("intent-llm")
        span.finish(status="ok", reason=None, elapsed_ms=3)
    with trace.stage("tools") as span:
        await asyncio.gather(_llm("selector"), _llm("matcher"))
        span.finish(status="degraded", reason="시간 초과", elapsed_ms=5)
    _close(trace)

    root = runs.root()
    assert root["name"] == "에이전트 생성 · round 0 · tools"
    assert [r["name"] for r in runs.children(root)] == ["1. intent", "2. tools"]
    tools = runs.run("2. tools")
    assert {r["name"] for r in runs.children(tools)} == {"selector", "matcher"}
    assert {str(r["trace_id"]) for r in runs.created} == {str(root["id"])}
    projects = {
        r.get("session_name") or r.get("project_name") for r in runs.created
    }
    assert projects == {PIPELINE_PROJECT_NAME}
    assert runs.final(tools)["outputs"] == {
        "status": "degraded", "reason": "시간 초과", "elapsed_ms": 5,
    }
    assert runs.final(root)["outputs"] == {
        "status": "tools_proposed", "steps": [],
    }


async def test_llm_call_is_recorded_once_even_with_global_tracing(
    runs, monkeypatch
):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    trace = _open()
    with trace.stage("intent"):
        await _llm()
    _close(trace)
    assert runs.names().count("llm") == 1


async def test_wizard_id_becomes_thread_id_on_every_run(runs):
    trace = _open(wizard_id=_WIZARD_ID)
    with trace.stage("intent"):
        await _llm()
    _close(trace)
    assert len(runs.names()) == 3
    threads = {runs.metadata(r).get("thread_id") for r in runs.created}
    assert threads == {_WIZARD_ID}


async def test_without_wizard_id_there_is_no_thread_key(runs):
    _close(_open())
    meta = runs.metadata(runs.root())
    assert meta["request_id"] == "req-1"
    assert "thread_id" not in meta


async def test_existing_tags_are_kept(runs):
    trace = _open(round_=2)
    with trace.stage("intent"):
        await _llm()
    _close(trace)
    expected = {
        "agent-create-pipeline", "request:req-1", "round:2", "stop:tools",
        "stage:intent",
    }
    assert expected <= set(runs.run("1. intent")["tags"])
    assert expected <= set(runs.run("llm")["tags"])


async def test_nonstop_name_and_tag(runs):
    _close(_open(stop_after=None))
    root = runs.root()
    assert root["name"] == "에이전트 생성 · round 0 · nonstop"
    assert "stop:none" in root["tags"]


async def test_stage_exception_keeps_type_only_and_propagates(runs):
    trace, original = _open(), ValueError(_SECRET)
    with pytest.raises(ValueError) as caught:
        with trace.stage("create"):
            raise original
    trace.close(status="failed", steps=[], error="ValueError")

    assert caught.value is original
    final = runs.final(runs.run("1. create"))
    assert final["error"] == "ValueError"
    assert final["outputs"]["status"] == "failed"
    assert runs.final(runs.root())["error"] == "ValueError"
    assert _SECRET not in runs.payload()
    assert get_current_run_tree() is None


async def test_failed_record_drops_reason(runs):
    """bind 실패 사유는 str(e) 라 입력값이 섞일 수 있다 (Design §3.2)."""
    trace = _open()
    with trace.stage("bind") as span:
        span.finish(status="failed", reason=_SECRET, elapsed_ms=1)
    _close(trace)
    final = runs.final(runs.run("1. bind"))
    assert final["error"] == "stage_failed"
    assert final["outputs"]["reason"] is None
    assert _SECRET not in runs.payload()


async def test_long_reason_is_truncated(runs):
    trace = _open()
    with trace.stage("tools") as span:
        span.finish(status="degraded", reason="가" * 500, elapsed_ms=1)
    _close(trace)
    assert len(runs.final(runs.run("1. tools"))["outputs"]["reason"]) == 200


@pytest.mark.parametrize("target,method", [
    (langsmith.Client, "create_run"),
    (langsmith.Client, "update_run"),
    (RunTree, "create_child"),
    (RunTree, "post"),
    (RunTree, "patch"),
])
async def test_tracing_failure_does_not_break_the_body(
    runs, monkeypatch, target, method
):
    monkeypatch.setattr(target, method, _raise)
    trace, ran = _open(), False
    with trace.stage("intent") as span:
        ran = True
        span.finish(status="ok", reason=None, elapsed_ms=1)
    _close(trace)
    assert ran


async def test_body_exception_survives_close_failure(runs, monkeypatch):
    monkeypatch.setattr(RunTree, "patch", _raise)
    trace = _open()
    with pytest.raises(ValueError, match="원래 예외"):
        with trace.stage("intent"):
            raise ValueError("원래 예외")


class _BrokenContext:
    """진입 또는 종료에서 실패하는 추적 컨텍스트."""

    def __init__(self, fail_on: str) -> None:
        self._fail_on = fail_on

    def __enter__(self):
        if self._fail_on == "enter":
            _raise()

    def __exit__(self, *exc):
        if self._fail_on == "exit":
            _raise()


@pytest.mark.parametrize("fail_on", ["enter", "exit"])
async def test_context_failure_still_runs_the_stage(runs, monkeypatch, fail_on):
    """Act-1 G-1 — 부모 지정이 실패해도 단계 본문과 run 종료는 그대로다."""
    monkeypatch.setattr(
        pipeline_trace, "tracing_context", lambda **kw: _BrokenContext(fail_on)
    )
    trace, ran = _open(), False
    with trace.stage("intent") as span:
        ran = True
        span.finish(status="ok", reason=None, elapsed_ms=1)
    _close(trace)
    assert ran
    assert runs.final(runs.run("1. intent"))["outputs"]["status"] == "ok"


async def test_context_exit_failure_keeps_body_exception(runs, monkeypatch):
    monkeypatch.setattr(
        pipeline_trace, "tracing_context", lambda **kw: _BrokenContext("exit")
    )
    with pytest.raises(ValueError, match="원래 예외"):
        with _open().stage("intent"):
            raise ValueError("원래 예외")


async def test_metadata_and_stage_inputs_are_fixed(runs):
    """Act-1 G-4 — 우리가 싣는 metadata 는 두 개뿐이고 단계 입력은 비어 있다."""
    trace = _open(wizard_id=_WIZARD_ID)
    with trace.stage("intent"):
        pass
    _close(trace)
    meta = runs.metadata(runs.root())
    added = {k for k in meta if not k.upper().startswith(("LANG", "LS_"))}
    assert added <= {"request_id", "thread_id", "revision_id"}
    assert {"request_id", "thread_id"} <= added
    assert runs.run("1. intent")["inputs"] == {}
