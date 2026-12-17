"""에이전트 생성 파이프라인 요청 1건을 LangSmith 트리 하나로 기록한다.

Design Ref: pipeline-trace-tree §11.1 — 루트 run 을 contextvar 가 아니라 이 객체가
들고 있다. SSE 라우터가 이벤트마다 새 task 로 제너레이터를 깨우므로 contextvar 는
단계 사이에서 유지되지 않는다. 부모 지정은 `stage()` 블록 안에서만 한다.
**`stage()` 안에서 `yield` 하지 말 것** — 추적 컨텍스트가 소비자 쪽으로 샌다.

루트·단계 run 에는 사용자 입력과 예외 메시지를 싣지 않는다 (§7).
추적 실패는 경고 로그만 남기고 본 흐름을 막지 않는다 (§6).
"""
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Any

from langsmith import tracing_context
from langsmith.run_trees import RunTree

from src.infrastructure.langsmith.langsmith import (
    PIPELINE_COMMON_TAG,
    PIPELINE_PROJECT_NAME,
    _tracing_enabled,
)
from src.infrastructure.logging import get_logger

logger = get_logger(__name__)

_ROOT_NAME = "에이전트 생성"
_NONSTOP = "nonstop"
_REASON_MAX = 200
_FAILED = "failed"
_ABORTED = "aborted"
_STAGE_FAILED_ERROR = "stage_failed"


def exception_status(error: BaseException | None) -> str:
    """결과 없이 끝났을 때의 상태. 취소·연결 종료는 실패와 구분한다."""
    return _FAILED if isinstance(error, Exception) else _ABORTED


class StageSpan:
    """단계 run 의 결과를 받는 핸들."""

    def __init__(self) -> None:
        self.outputs: dict[str, Any] = {}
        self.error: str | None = None

    def finish(self, *, status: str, reason: str | None, elapsed_ms: int) -> None:
        # failed 의 사유는 str(e) 에서 오므로 입력값이 섞일 수 있다 (§3.2)
        failed = status == _FAILED
        self.outputs = {
            "status": status,
            "reason": None if failed or reason is None else reason[:_REASON_MAX],
            "elapsed_ms": elapsed_ms,
        }
        self.error = _STAGE_FAILED_ERROR if failed else None

    def fail(self, error: BaseException) -> None:
        self.outputs = {"status": exception_status(error)}
        self.error = type(error).__name__


class PipelineTrace:
    """루트 run 의 소유자. 루트가 없으면 모든 동작이 비어 있다."""

    def __init__(self, root: RunTree | None = None) -> None:
        self._root = root
        self._stage_count = 0

    @classmethod
    def open(
        cls,
        *,
        request_id: str,
        round_: int,
        stop_after: str | None,
        inputs: dict[str, Any],
        wizard_id: str | None = None,
    ) -> "PipelineTrace":
        if not _tracing_enabled():
            return cls()
        metadata = {"request_id": request_id}
        if wizard_id:
            metadata["thread_id"] = wizard_id  # LangSmith Threads 묶음 키
        try:
            root = RunTree(
                name=f"{_ROOT_NAME} · round {round_} · {stop_after or _NONSTOP}",
                run_type="chain",
                inputs=inputs,
                project_name=PIPELINE_PROJECT_NAME,
                tags=[
                    PIPELINE_COMMON_TAG,
                    f"request:{request_id}",
                    f"round:{round_}",
                    f"stop:{stop_after or 'none'}",
                ],
                extra={"metadata": metadata},
            )
            root.post()
        except Exception as e:
            logger.warning("pipeline trace open failed", error_type=type(e).__name__)
            return cls()
        return cls(root)

    @contextmanager
    def stage(self, stage: str) -> Iterator[StageSpan]:
        """단계 run 을 열고, 블록 안의 LLM 호출을 그 자식으로 만든다."""
        span = StageSpan()
        child = self._open_child(stage)
        if child is None:
            yield span
            return
        # 컨텍스트 개폐는 본문과 분리한다 — 추적이 실패해도 단계는 실행된다 (§6)
        context = _enter_parent(child)
        try:
            yield span
        except BaseException as e:
            span.fail(e)
            raise
        finally:
            _exit_parent(context)
            _close_run(child, span.outputs, span.error)

    def close(
        self,
        *,
        status: str,
        steps: list[dict[str, Any]],
        error: str | None = None,
    ) -> None:
        if self._root is not None:
            _close_run(self._root, {"status": status, "steps": steps}, error)

    def _open_child(self, stage: str) -> RunTree | None:
        if self._root is None:
            return None
        self._stage_count += 1
        try:
            child = self._root.create_child(
                name=f"{self._stage_count}. {stage}",
                run_type="chain",
                inputs={},
                tags=[*(self._root.tags or []), f"stage:{stage}"],
            )
            child.post()
        except Exception as e:
            logger.warning(
                "pipeline trace stage failed", stage=stage, error_type=type(e).__name__
            )
            return None
        return child


def _enter_parent(run: RunTree) -> AbstractContextManager | None:
    try:
        context = tracing_context(
            parent=run, enabled=True, project_name=PIPELINE_PROJECT_NAME
        )
        context.__enter__()
    except Exception as e:
        logger.warning("pipeline trace context failed", error_type=type(e).__name__)
        return None
    return context


def _exit_parent(context: AbstractContextManager | None) -> None:
    if context is None:
        return
    try:
        context.__exit__(None, None, None)
    except Exception as e:
        logger.warning("pipeline trace context failed", error_type=type(e).__name__)


def _close_run(run: RunTree, outputs: dict[str, Any], error: str | None) -> None:
    try:
        run.end(outputs=outputs, error=error)
        run.patch()
    except Exception as e:
        logger.warning("pipeline trace close failed", error_type=type(e).__name__)
