"""ToolCandidateReaderPort — Design §2.3 / §9.1.

파이프라인이 도구 후보를 얻는 유일한 창구. 구현은 tool_catalog 를 읽는
infrastructure 어댑터다 (Do module-3).
"""
from abc import ABC, abstractmethod
from collections.abc import Sequence

from src.domain.agent_create_pipeline.roles import RolePlannerResult, RoleSplitMode
from src.domain.tool_selection.schemas import ToolCandidate


class ToolCandidateReaderPort(ABC):
    """전체 활성 도구를 셀렉터 후보로 제공한다."""

    @abstractmethod
    async def list_active(self) -> tuple[ToolCandidate, ...]:
        """활성 도구 전체를 카탈로그 표기(tool_id)로 반환한다.

        구현 계약:
        1. **예외를 발생시키지 않는다** — 조회 실패는 빈 튜플 + 로그로 표현한다.
           빈 후보는 파이프라인이 "추천 없음(fallback)"으로 강하시킨다
           (degraded 경계: 사용자 지정 tool_ids 만으로도 쓸 수 있는 결과가 있다).
        2. 순서는 결정적이어야 한다 — 셀렉터 final_ids 순서의 기준이 된다.
        """


class RolePlannerPort(ABC):
    """역할 분담 계획 — wizard-role-subagents Design §2.3.

    구현 계약: **예외를 발생시키지 않는다.** LLM 실패·시간 초과·응답 오류는
    `RolePlannerResult(degraded=True, reason=…)` 로 돌려준다. 파이프라인은
    분할 없이 진행한다(쓸 수 있는 결과가 이미 있으므로).
    """

    @abstractmethod
    async def plan(
        self,
        *,
        user_request: str,
        mode: RoleSplitMode,
        candidates: Sequence[ToolCandidate],
        request_id: str,
    ) -> RolePlannerResult:
        """확정 도구 후보로 담당별 이름·역할·도구·지침 초안을 만든다."""
