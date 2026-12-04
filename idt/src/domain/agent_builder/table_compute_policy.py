"""표 계산 워커 자동 추가 규칙 (table-compute-worker Design §3.1).

엑셀 생성 도구(excel_export)를 가진 에이전트에, 파일 없이 표 값을 계산하는 워커를
실행용 워크플로에만 덧붙인다(저장된 에이전트 정의는 그대로).
tool_id 를 excel_export 로 두어 도구 권한 판정이 엑셀과 같게 따라간다.
순수 도메인 — 외부 의존 없음.
"""
from __future__ import annotations

from src.domain.agent_builder.schemas import WorkerDefinition

EXCEL_TOOL_ID = "excel_export"
TABLE_COMPUTE_WORKER_ID = "table_compute_worker"
TABLE_COMPUTE_MODE = "compute"
TABLE_COMPUTE_DESCRIPTION = (
    "표 계산: 이미 수집했거나 이전 턴에서 이어받은 표로 합계·평균·순위·특정 행 값을 "
    "코드로 계산해 값만 돌려준다. 파일을 만들지 않는다. "
    "사용자가 엑셀 파일을 원하면 엑셀 생성 워커를 쓴다."
)


def is_table_compute(worker: WorkerDefinition) -> bool:
    """tool_config.mode 가 compute 인 excel_export 워커인가."""
    config = worker.tool_config or {}
    return worker.tool_id == EXCEL_TOOL_ID and config.get("mode") == TABLE_COMPUTE_MODE


def attach_table_compute(workers: list[WorkerDefinition]) -> list[WorkerDefinition]:
    """excel_export 워커가 있고 표 계산 워커가 없으면 맨 뒤에 하나 추가(새 리스트)."""
    has_excel = any(
        w.worker_type == "tool" and w.tool_id == EXCEL_TOOL_ID for w in workers
    )
    if not has_excel or any(is_table_compute(w) for w in workers):
        return list(workers)
    last_order = max((w.sort_order for w in workers), default=0)
    return [*workers, WorkerDefinition(
        tool_id=EXCEL_TOOL_ID,
        worker_id=TABLE_COMPUTE_WORKER_ID,
        description=TABLE_COMPUTE_DESCRIPTION,
        sort_order=last_order + 1,
        tool_config={"mode": TABLE_COMPUTE_MODE},
    )]
