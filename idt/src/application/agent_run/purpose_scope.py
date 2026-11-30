"""호출 구간만 ai_llm_call.purpose 를 바꾸고 끝나면 이전 값으로 되돌린다.

reference-direct-answer: 근거 판정 호출이 감싸는 노드의 purpose(final_answer 등)로
기록되던 것을 hallucination_check 로 남긴다. 관측성 실패는 본 흐름을 막지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from src.application.agent_run.context import get_current_run_context
from src.domain.agent_run.value_objects import RunPurpose


def _set(callback, purpose: RunPurpose | None) -> None:
    try:
        callback.set_purpose(purpose)
    except Exception:  # noqa: BLE001 — 관측성 실패는 본 흐름 차단 X
        pass


@contextmanager
def purpose_scope(purpose: RunPurpose) -> Iterator[None]:
    ctx = get_current_run_context()
    if ctx is None:
        yield
        return
    previous = getattr(ctx.callback, "current_purpose", None)
    _set(ctx.callback, purpose)
    try:
        yield
    finally:
        _set(ctx.callback, previous)
