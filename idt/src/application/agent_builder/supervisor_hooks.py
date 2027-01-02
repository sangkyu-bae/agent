"""Supervisor 루프 확장을 위한 Hook 프로토콜."""
from typing import Protocol

from src.application.agent_builder.search_pipeline import (
    is_search_result,
    latest_user_question,
)
from src.application.agent_builder.supervisor_state import SupervisorState
from src.application.agent_builder.message_content import message_text
from src.domain.conversation.analysis_snapshot_policy import AnalysisSnapshotPolicy
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.visualization.policies import VisualizationRoutingPolicy


def is_current_turn_search_result(msg) -> bool:
    """현재 턴에서 수집한 검색결과 식별 — 재주입분(이전 턴 스냅샷) 제외.

    data-inventory-requery D2: 재주입분은 강제 라우팅의 근거가 아니다.

    mcp-tool-category-routing §5 D-07: WorkerRunCapHooks도 '이번 턴에 실행됐나'를
    같은 기준으로 판정해야 하므로 공개 이름을 부여했다(판정 규칙 단일 출처).
    """
    return is_search_result(msg) and not AnalysisSnapshotPolicy.is_reinjected(
        message_text(msg)
    )


# 기존 내부 호출부 보존용 별칭 — 동작 변화 없음.
_is_current_turn_search_result = is_current_turn_search_result


class SupervisorHooks(Protocol):
    def force_worker(self, state: SupervisorState) -> str | None: ...
    def skip_workers(self, state: SupervisorState) -> list[str]: ...


class DefaultHooks:
    def force_worker(self, state: SupervisorState) -> str | None:
        return None

    def skip_workers(self, state: SupervisorState) -> list[str]:
        return []


class AttachmentRoutingHooks:
    """분석 가능한 데이터가 있으면 분석 워커로 결정적 강제 라우팅.

    트리거 2종:
    - 엑셀 등 분석 가능한 첨부 (supervisor-attachment-routing)
    - 시각화 의도 + 수집된 검색 결과 (supervisor-viz-routing)
      → supervisor LLM이 검색 결과만으로 FINISH 해 차트 경로
        (analysis → chart_router → chart_builder)를 건너뛰는 것을 차단.

    첨부 트리거는 실행당 1회만 강제한다(attachment-force-once). 시각화 트리거는
    분석 워커 직후만 막는다 — 검색 뒤 분석을 다시 강제하는 것이 그 경로의 목적이다.
    강제 뒤에는 LLM이 결과를 종합/FINISH 하거나 분석 워커를 직접 다시 고른다.
    """

    # 강제 라우팅 대상 첨부 타입 (현재 excel만; 추후 확장)
    _ROUTABLE_TYPES = ("excel",)

    def __init__(
        self,
        analysis_worker_ids: list[str],
        viz_policy: VisualizationRoutingPolicy | None = None,
        logger: LoggerInterface | None = None,
    ) -> None:
        # viz_policy=None이면 시각화 의도 강제 비활성 (하위호환).
        # logger=None이면 무로그 (data-inventory-requery D5 — additive opt-in).
        self._analysis_worker_ids = analysis_worker_ids
        self._viz_policy = viz_policy
        self._logger = logger

    def force_worker(self, state: SupervisorState) -> str | None:
        if not self._analysis_worker_ids:
            return None
        target = self._analysis_worker_ids[0]
        # 공통 가드: 분석 워커 직후 재강제 금지 + 시각화 완료 후 재강제 금지
        if state.get("last_worker_id") == target:
            return None
        if state.get("visualization_done"):
            return None
        # attachment-force-once Design §3.1: 첨부 강제는 실행당 1회 (Plan SC-1).
        attachment = self._has_routable_attachment(state)
        if attachment and not self._already_forced(state, target):
            return target
        if self._viz_intent_with_search_results(state):
            return target
        return None

    @staticmethod
    def _already_forced(state: SupervisorState, target: str) -> bool:
        """이번 실행에서 target 을 이미 강제했는가.

        forced_worker 는 강제할 때 기록되고 실행 시작 때만 비워진다. 다른 워커가
        끝날 때마다 분석 워커를 다시 강제하면 그 워커의 연속 호출 횟수가 매번 1 로
        돌아가 반복 상한이 작동하지 않는다(엑셀 워커 12회 호출, 2026-12-30 실측).
        """
        return state.get("forced_worker") == target

    def _has_routable_attachment(self, state: SupervisorState) -> bool:
        attachments = state.get("attachments", []) or []
        return any(a.get("type") in self._ROUTABLE_TYPES for a in attachments)

    def _viz_intent_with_search_results(self, state: SupervisorState) -> bool:
        """시각화 의도 + '현재 턴에서 수집한' 검색 결과 → 분석 강제 대상.

        검색 결과가 없으면 침묵(D3) — 데이터 없는 강제 분석은 대화 문맥
        fallback이 환각 차트를 만들 수 있어 prompt 유도에만 맡긴다.

        data-inventory-requery D2: 재주입분(이전 턴 스냅샷)만 있으면 침묵 —
        첫 라우팅은 supervisor LLM이 보유 데이터 인벤토리를 근거로
        재사용/재수집을 판단한다 (검색 실행 후에는 기존대로 강제).
        """
        if self._viz_policy is None:
            return False
        messages = state.get("messages", []) or []
        if not self._viz_policy.explicit_request(latest_user_question(messages)):
            return False
        has_current = any(_is_current_turn_search_result(m) for m in messages)
        if not has_current and self._logger is not None and any(
            is_search_result(m) for m in messages
        ):
            self._logger.info(
                "viz force-routing skipped: only reinjected data present",
            )
        return has_current

    def skip_workers(self, state: SupervisorState) -> list[str]:
        # supervisor-chart-builder-node: 시각화 처리가 끝나면 분석 워커를 skip 처리해
        # supervisor LLM의 분석워커 재선택(무한루프)을 결정적으로 차단한다.
        if state.get("visualization_done"):
            return list(self._analysis_worker_ids)
        return []
