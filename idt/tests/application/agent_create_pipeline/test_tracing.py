"""파이프라인 추적 트리 배선 테스트 — pipeline-trace-tree Design §8.2 (T-05~T-13).

협력자 fake 는 `test_use_case` 의 것을 그대로 재사용한다 (빌더 중복 금지).
각 fake 의 실행 시점에 현재 run tree 를 읽어, 추적 스코프가 **어느 호출 스택까지
닿는지**를 관측한다. LangSmith 전송은 recorder 가 가로챈다.

선행 사이클(pipeline-langsmith-tracing)에서 고정한 성질도 유지한다:
  · 스코프가 `yield` 를 가로지르지 않는다 (선행 Design §7-2)
  · 파이프라인을 거치지 않는 직접 호출에는 붙지 않는다 (선행 Design §2-2)
"""
import asyncio

import langsmith
import pytest
from langchain_core.runnables import RunnableLambda
from langsmith.run_helpers import get_current_run_tree
from langsmith.run_trees import RunTree

from src.application.agent_create_pipeline.events import (
    PipelineOutcome,
    StageEvent,
)
from src.domain.agent_create_pipeline.stages import PipelineStop
from src.infrastructure.langsmith import pipeline_trace
from src.infrastructure.langsmith.langsmith import PIPELINE_PROJECT_NAME

from tests.application.agent_create_pipeline.test_use_case import (
    FakeComposeUC,
    FakeCreateUC,
    FakeIntentUC,
    FakeSelector,
    _agent_response,
    _compose_result,
    _drain,
    _intent_ok,
    _pipeline,
    _selection,
)
from tests.infrastructure.langsmith import recorder as rec

_SECRET = "SECRET-USER-TEXT"
_WIZARD_ID = "7a0f6d5e-1c1b-4a57-9d0e-2f3f0f6f1a11"


@pytest.fixture(autouse=True)
def runs(monkeypatch: pytest.MonkeyPatch) -> rec.RunRecorder:
    return rec.install(monkeypatch)


def _observed_tags() -> list[str] | None:
    """지금 이 호출 스택에 걸린 추적 태그 (없으면 None)."""
    run = get_current_run_tree()
    return None if run is None else list(run.tags or [])


async def _llm(name: str):
    return await RunnableLambda(lambda x: x).with_config(run_name=name).ainvoke(1)


# ── 관측용 fake (협력자 실행 시점의 스코프를 기록) ──────────────────────────


class SpyIntentUC(FakeIntentUC):
    def __init__(self) -> None:
        super().__init__(_intent_ok())
        self.seen_tags: list[str] | None = None
        self.seen_project: str | None = None

    async def execute(self, **kwargs):
        self.seen_tags = _observed_tags()
        run = get_current_run_tree()
        self.seen_project = None if run is None else run.session_name
        await _llm("intent-llm")
        return await super().execute(**kwargs)


class SpySelector(FakeSelector):
    def __init__(self) -> None:
        super().__init__(_selection())
        self.seen_tags: list[str] | None = None

    async def select(self, query, candidates, **kwargs):
        self.seen_tags = _observed_tags()
        return await super().select(query, candidates, **kwargs)


class SpyComposeUC(FakeComposeUC):
    def __init__(self, **kwargs) -> None:
        super().__init__(_compose_result(), **kwargs)
        self.seen_tags: list[str] | None = None

    async def compose(self, **kwargs):
        self.seen_tags = _observed_tags()
        return await super().compose(**kwargs)


def _spy_pipeline():
    intent, selector, compose = SpyIntentUC(), SpySelector(), SpyComposeUC()
    use_case, _ = _pipeline(intent=intent, compose=compose)
    # _pipeline 은 selector 를 selection 인자로만 받으므로 직접 교체한다.
    use_case._selector = selector
    return use_case, intent, selector, compose


async def _drain_like_sse(use_case, **kwargs) -> list:
    """SSE 라우터와 같은 소비 방식 — anext 마다 새 task."""
    kwargs = {"user_id": "u1", "user_request": "봇", "request_id": "r", **kwargs}
    generator, items = use_case.run(**kwargs), []
    while True:
        try:
            items.append(await asyncio.ensure_future(anext(generator)))
        except StopAsyncIteration:
            return items


# ── 트리 모양 ───────────────────────────────────────────────────────────────


class TestTree:
    @pytest.mark.parametrize("drain", [_drain, _drain_like_sse])
    async def test_one_root_with_every_stage(self, runs, drain) -> None:
        """T-02·T-10·T-11 — LLM 없는 create·bind 도 보인다."""
        use_case, *_ = _spy_pipeline()
        await drain(use_case)
        root = runs.root()
        names = [r["name"] for r in runs.children(root)]
        assert names == [
            "1. intent", "2. tools", "3. prompt", "4. create", "5. bind",
        ]
        llm = runs.run("intent-llm")
        assert str(llm["parent_run_id"]) == str(runs.run("1. intent")["id"])

    async def test_root_output_has_status_and_steps(self, runs) -> None:
        use_case, *_ = _spy_pipeline()
        events = await _drain(use_case)
        outcome = next(e for e in events if isinstance(e, PipelineOutcome))
        outputs = runs.final(runs.root())["outputs"]
        assert outputs["status"] == outcome.status
        assert outputs["steps"][0]["stage"] == "intent"
        assert set(outputs["steps"][0]) == {"stage", "status", "elapsed_ms"}

    async def test_wizard_id_is_the_thread(self, runs) -> None:
        use_case, *_ = _spy_pipeline()
        await _drain(use_case, wizard_id=_WIZARD_ID)
        runs.names()
        threads = {runs.metadata(r).get("thread_id") for r in runs.created}
        assert threads == {_WIZARD_ID}

    async def test_root_inputs_are_metadata_only(self, runs) -> None:
        """T-05 — 허용 목록 고정. 키를 늘리려면 이 테스트를 바꿔야 한다."""
        use_case, *_ = _spy_pipeline()
        await _drain(use_case)
        assert set(runs.root()["inputs"]) == {
            "round", "stop_after", "request_length", "history_count",
            "answer_count", "tool_count", "tools_confirmed", "intent_reused",
            "roles_decided",
        }


class TestNoUserTextLeaves:
    """T-06 — 요청 원문·이름·예외 메시지가 전송 내용에 없다."""

    async def test_request_and_name(self, runs) -> None:
        use_case, *_ = _spy_pipeline()
        await _drain(use_case, user_request=_SECRET, name=_SECRET)
        runs.names()
        assert _SECRET not in repr(runs.created) + repr(runs.updated)

    async def test_create_exception_message(self, runs) -> None:
        create = FakeCreateUC(_agent_response(), error=ValueError(_SECRET))
        use_case, _ = _pipeline(create=create)
        with pytest.raises(ValueError, match=_SECRET):
            await _drain(use_case)
        final = runs.final(runs.root())
        assert final["error"] == "ValueError"
        assert final["outputs"]["status"] == "failed"
        assert _SECRET not in repr(runs.created) + repr(runs.updated)

    async def test_bind_failure_reason(self, runs) -> None:
        compose = SpyComposeUC(bind_error=RuntimeError(_SECRET))
        use_case, _ = _pipeline(compose=compose)
        await _drain(use_case)
        bind = runs.children(runs.root())[-1]
        assert runs.final(bind)["error"] == "stage_failed"
        assert _SECRET not in repr(runs.created) + repr(runs.updated)


# ── 세 LLM 단계 모두 추적 스코프 안에서 실행된다 ────────────────────────────


class TestStageScopeReachesCollaborators:
    async def test_each_llm_stage_is_traced_with_tags(self) -> None:
        use_case, intent, selector, compose = _spy_pipeline()
        await _drain(use_case, request_id="req-t6")
        assert intent.seen_project == PIPELINE_PROJECT_NAME
        assert {"stage:intent", "request:req-t6"} <= set(intent.seen_tags)
        assert "stage:tools" in selector.seen_tags
        assert "stage:prompt" in compose.seen_tags

    async def test_round_and_stop_propagate(self) -> None:
        use_case, intent, _, _ = _spy_pipeline()
        await _drain(use_case, round_=1, stop_after=PipelineStop.TOOLS)
        assert {"round:1", "stop:tools"} <= set(intent.seen_tags)


# ── 스코프가 yield 를 가로지르지 않는다 ─────────────────────────────────────


class TestScopeDoesNotCrossYield:
    async def test_consumer_never_sees_parent(self) -> None:
        use_case, *_ = _spy_pipeline()
        leaked = []
        async for event in use_case.run(
            user_id="u1", user_request="봇", request_id="req-t5",
        ):
            if get_current_run_tree() is not None:
                leaked.append(getattr(event, "kind", type(event).__name__))
        assert leaked == [], f"추적 스코프가 소비자로 샜다: {leaked}"
        assert get_current_run_tree() is None

    async def test_scope_closed_even_when_stage_raises(self) -> None:
        use_case, _ = _pipeline(
            compose=SpyComposeUC(compose_error=RuntimeError("prompt boom"))
        )
        with pytest.raises(RuntimeError):
            await _drain(use_case)
        assert get_current_run_tree() is None


class TestAbandonedRun:
    """T-08 — 중간에 끝나도 루트가 열린 채 남지 않는다."""

    async def test_consumer_disappears_at_yield(self, runs) -> None:
        use_case, *_ = _spy_pipeline()
        generator = use_case.run(user_id="u", user_request="봇", request_id="r")
        await asyncio.ensure_future(anext(generator))
        await asyncio.ensure_future(anext(generator))
        del generator
        await rec.settle()
        assert runs.final(runs.root())["outputs"]["status"] == "aborted"

    async def test_cancelled_during_stage(self, runs) -> None:
        class SlowIntentUC(FakeIntentUC):
            async def execute(self, **kwargs):
                await asyncio.sleep(30)

        use_case, _ = _pipeline(intent=SlowIntentUC(_intent_ok()))
        generator = use_case.run(user_id="u", user_request="봇", request_id="r")
        await asyncio.ensure_future(anext(generator))
        task = asyncio.ensure_future(anext(generator))
        await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert runs.final(runs.root())["outputs"]["status"] == "aborted"
        assert runs.final(runs.run("1. intent"))["outputs"]["status"] == "aborted"


# ── 파이프라인 밖 호출에는 붙지 않는다 ──────────────────────────────────────


class TestSharedSingletonIsolation:
    """`_intent_use_case` / `_prompt_f` 는 독립 라우터와 공유되는 싱글턴이다."""

    async def test_direct_calls_have_no_parent(self) -> None:
        use_case, intent, _, compose = _spy_pipeline()
        await _drain(use_case)
        assert intent.seen_tags is not None and compose.seen_tags is not None

        await intent.execute(message="직접 호출", spec=None, request_id="d")
        await compose.compose(user_id="u1", user_request="직접", request_id="d")
        assert intent.seen_tags is None and compose.seen_tags is None


# ── 회귀: 추적이 이벤트 계약을 바꾸지 않는다 ────────────────────────────────


class TestNoBehaviourChange:
    async def _kinds(self) -> list[str]:
        use_case, *_ = _spy_pipeline()
        events = await _drain(use_case)
        assert isinstance(events[-1], PipelineOutcome)
        return [e.kind for e in events if isinstance(e, StageEvent)]

    async def test_same_events_with_without_and_broken_tracing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        traced = await self._kinds()
        assert traced == ["stage_started", "stage_completed"] * 5

        def boom(self, *args, **kwargs):
            raise RuntimeError("langsmith unavailable")

        monkeypatch.setattr(langsmith.Client, "create_run", boom)
        assert await self._kinds() == traced

        monkeypatch.delenv("LANGCHAIN_API_KEY", raising=False)
        monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
        assert await self._kinds() == traced

    @pytest.mark.parametrize("target,name", [
        (RunTree, "post"),
        (RunTree, "create_child"),
        (RunTree, "patch"),
        (pipeline_trace, "tracing_context"),
    ])
    async def test_each_failure_point_keeps_events_and_outcome(
        self, monkeypatch: pytest.MonkeyPatch, target, name
    ) -> None:
        """T-09 — 어느 지점이 실패해도 이벤트 순서와 최종 결과가 같다."""

        def shape(events) -> list:
            return [
                (e.kind, e.record.stage, e.record.status, e.record.reason)
                if isinstance(e, StageEvent)
                else (e.status, e.agent_id, e.assembled_prompt, e.final_tool_ids)
                for e in events
            ]

        expected = shape(await _drain(_spy_pipeline()[0]))

        def boom(*args, **kwargs):
            raise RuntimeError("langsmith unavailable")

        monkeypatch.setattr(target, name, boom)
        assert shape(await _drain(_spy_pipeline()[0])) == expected
