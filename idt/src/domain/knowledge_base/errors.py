"""KB 범위 변경·에이전트 공개 판정 오류 (kb-scope-publish-sync Design §3.1)."""

from __future__ import annotations

from typing import Any

from src.domain.knowledge_base.interfaces import KbAgentRef


class KbScopeNarrowingBlockedError(Exception):
    """좁히기 차단 — 새 범위보다 넓게 공개된 에이전트가 이 KB 를 쓴다 (409)."""

    def __init__(self, kb_id: str, agents: list[KbAgentRef]) -> None:
        super().__init__(f"Knowledge base '{kb_id}' is used by wider agents")
        self.kb_id = kb_id
        self.agents = agents


class KbScopeTooNarrowError(ValueError):
    """에이전트 공개가 KB 범위로 막힘 (409 KB_SCOPE_TOO_NARROW — 기존 상태 유지).

    ValueError 상속 — 기존 `except ValueError` 경로 호환. str(e) 는 기존 문구 그대로.
    """

    def __init__(
        self,
        message: str,
        *,
        requested: str,
        max_visibility: str,
        required_scope: str,
        target_department_id: str | None,
        kbs: list[dict[str, Any]],
    ) -> None:
        super().__init__(message)
        self.requested = requested
        self.max_visibility = max_visibility
        self.required_scope = required_scope
        self.target_department_id = target_department_id
        self.kbs = kbs
