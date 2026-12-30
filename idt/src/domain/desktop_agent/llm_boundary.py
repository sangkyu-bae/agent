"""외부 LLM 차단. Design Ref: windows-desktop-agent §7.1. Plan SC: SC-6."""

from __future__ import annotations

from enum import Enum

from src.domain.desktop_agent.errors import ExternalLlmBlockedError


class Boundary(str, Enum):
    INTERNAL = "internal"
    EXTERNAL = "external"


def decide_boundary(host: str | None, internal_hosts: frozenset[str]) -> Boundary:
    """주소를 모르면 외부로 본다. 와일드카드와 부분 일치는 쓰지 않는다."""
    if host and host.lower() in internal_hosts:
        return Boundary.INTERNAL
    return Boundary.EXTERNAL


def ensure_allowed(
    boundary: Boundary,
    *,
    user_id: str,
    device_id: str,
    pc_allows_external: bool,
    test_devices: frozenset[str],
) -> None:
    if boundary is Boundary.INTERNAL:
        return
    if not pc_allows_external or f"{user_id}:{device_id}" not in test_devices:
        raise ExternalLlmBlockedError()
