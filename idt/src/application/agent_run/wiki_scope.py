"""하위 에이전트 실행 구간의 위키 조회 기준 에이전트 (subagent-wiki-scope).

Design Ref: subagent-wiki-scope §3.1 — RunContext.agent_id(최상위 에이전트,
실행 기록·이미지 생성·시장 분석 포지션이 읽는다)는 바꾸지 않고, 위키 조회 키만
별도 ContextVar로 하위 그래프 구간에 한정해 바꾼다. purpose_scope와 같은 방식.

위키 도구(wiki_read·wiki_list·위키 우선 검색)는 current_wiki_agent_id()로만
조회 키를 얻는다.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from src.application.agent_run.context import get_current_run_context

_wiki_agent_id: ContextVar[str | None] = ContextVar("_wiki_agent_id", default=None)


@contextmanager
def wiki_agent_scope(agent_id: str | None) -> Iterator[None]:
    """블록 안에서 위키 조회 기준 에이전트를 agent_id로 바꾼다. 빈 값이면 그대로."""
    if not agent_id:
        yield
        return
    token = _wiki_agent_id.set(agent_id)
    try:
        yield
    finally:
        _wiki_agent_id.reset(token)


def current_wiki_agent_id() -> str | None:
    """스코프 값 → 없으면 RunContext.agent_id → 둘 다 없으면 None."""
    scoped = _wiki_agent_id.get()
    if scoped:
        return scoped
    ctx = get_current_run_context()
    return getattr(ctx, "agent_id", None) if ctx is not None else None
