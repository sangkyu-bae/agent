"""실행 상태 전이. Design Ref: windows-desktop-agent §3.4."""

from __future__ import annotations

from enum import Enum

from src.domain.desktop_agent.errors import InvalidRunTransitionError


class RunStatus(str, Enum):
    PREPARED = "prepared"
    RUNNING = "running"
    DONE = "done"
    STOPPED_BY_USER = "stopped_by_user"
    DENIED_BY_USER = "denied_by_user"
    BLOCKED_BY_POLICY = "blocked_by_policy"
    TARGET_NOT_FOUND = "target_not_found"
    VERIFY_FAILED = "verify_failed"
    RESULT_UNKNOWN = "result_unknown"
    FAILED = "failed"


FINAL = frozenset(RunStatus) - {RunStatus.PREPARED, RunStatus.RUNNING}

_NEXT = {
    # 화면을 조작하기 전에 끝난 경우만 허용한다. 실행하지 않은 작업은 done 이 될 수 없다.
    RunStatus.PREPARED: frozenset(
        {
            RunStatus.RUNNING,
            RunStatus.DENIED_BY_USER,
            RunStatus.BLOCKED_BY_POLICY,
            RunStatus.STOPPED_BY_USER,
            RunStatus.FAILED,
        }
    ),
    RunStatus.RUNNING: FINAL,
}


def ensure_transition(before: RunStatus, after: RunStatus) -> None:
    if after not in _NEXT.get(before, frozenset()):
        raise InvalidRunTransitionError()
