"""Custom Supervisor 그래프의 상태 정의."""
from typing import Annotated

from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


def merge_analysis_sources(
    left: list[dict] | None, right: list[dict] | None,
) -> list[dict]:
    """analysis_source reducer (excel-report-pivot-sources Design §3.8).

    right에 있는 origin(워커)의 기존 항목은 전부 교체, 나머지는 유지한다 —
    위키 워커 원천이 뒤이어 도는 분석 워커에 지워지지 않고, 같은 워커가 다시
    돌면 그 워커 원천만 새것으로 바뀐다. 그래프는 매 실행 [] 로 시작한다.
    """
    incoming = list(right or [])
    replaced = {e.get("origin") for e in incoming}
    kept = [e for e in left or [] if e.get("origin") not in replaced]
    return kept + incoming


class SupervisorState(TypedDict):
    messages: Annotated[list, add_messages]

    iteration_count: int
    max_iterations: int
    token_usage: int
    token_limit: int

    next_worker: str
    last_worker_id: str
    available_workers: list[str]

    quality_gate_enabled: bool
    retry_counts: dict[str, int]
    max_retries_per_worker: int

    # attachment-force-once: 마지막으로 강제 라우팅한 워커. 실행 시작 때만 비운다.
    # AttachmentRoutingHooks 가 "이번 실행에서 이미 강제했는가"를 이 값으로 판정하므로
    # LLM 결정 경로에서 비우면 첨부 강제가 되살아난다.
    forced_worker: str
    skipped_workers: list[str]

    # worker-context-injection §3.1: supervisor가 선택한 워커에게 내리는 작업 지시.
    # 워커는 supervisor_prompt를 보지 못하므로 '지금 무엇을 하는가'를 여기로 받는다.
    # 빈 문자열이면 _wrap_worker가 기존 범용 문구로 폴백한다.
    worker_task: str

    # agent-recursion-limit D5: 반복 한도 도달 플래그.
    # supervisor 가드가 세우면 route_to_worker_or_final이 final_answer로 우회하고
    # final_answer는 안내 지시를, run_agent_use_case는 payload 플래그를 부착한다.
    limit_reached: bool

    # agent-token-limit D8: 한도 도달 사유 ("iteration" | "token" | ""). limit_reached와
    # 함께 세워진다. final_answer 안내 문구·payload 사유 분기에만 쓰이고 라우팅은 읽지
    # 않는다 — 라우팅은 limit_reached 하나로 충분하다.
    limit_reason: str

    # wiki-guided-routing D4: 직전 워커의 도구 오류 요약(ToolErrorPolicy). 워커 노드가
    # 매번 덮어쓰고(성공 시 ""), supervisor는 비어 있지 않을 때만 "[직전 수집 실패]"
    # 블록을 렌더한 뒤 ""로 리셋한다 — 블록은 실패 직후 결정 1회에만 나타난다.
    last_worker_error: str

    # supervisor-early-finish-fix D-02: 직전 수집 워커의 '빈 결과' 사유 요약.
    # last_worker_error 동형 — 워커가 매번 덮어쓰고(정상 시 ""), supervisor가
    # "[수집 결과 확인 필요]" 블록을 렌더한 뒤 ""로 리셋한다.
    # 도구는 성공했으나 유효 데이터가 없는 상태로, 도구 오류와 구분된다.
    last_worker_empty: str

    # worker-capability-denial-guard D-02: 직전 워커 산출의 '능력 부정' 사유 요약.
    # last_worker_empty 동형 — 워커 노드가 매번 덮어쓰고(정상 시 ""), supervisor가
    # "[워커 능력 부정 감지]" 블록을 렌더한 뒤 ""로 리셋한다.
    # 워커가 자기 도구 범위를 에이전트 전체 능력으로 착각해 '어떤 도구로도 불가'라
    # 선언한 상태로, 도구 오류·빈 결과와 구분된다 (런 031564e4 실측).
    last_worker_denial: str

    # supervisor-early-finish-fix D-05: FINISH 되물음 1회 기회 보유 플래그.
    # supervisor가 빈 결과 블록을 렌더할 때 True, 재진입 시 False로 소진된다.
    # worker-capability-denial-guard D-06: 능력 부정 블록도 같은 플래그를 세운다 —
    # 두 사유 합산 1회. 플래그를 나누면 상한 논리가 둘로 갈라진다.
    # route_to_worker_or_final이 읽어 __end__를 supervisor로 되돌린다.
    # 카운터가 아니라 플래그인 이유: 신호 리셋과 짝지어 1회 상한이 구조적으로
    # 보장되기 때문 (Design §2.2).
    finish_challenge_pending: bool

    # worker-capability-denial-guard Act-1 (Gap-03): 되물음 사유 종류
    # ("empty" | "denial" | ""). pending과 함께 세워지고 재진입 시 함께 소진된다.
    # 신호 채널은 블록 렌더 직후 리셋되므로, 재결정에서 '왜 되돌려졌는가'를
    # 짧은 리마인더로 알리려면 종류만 따로 남겨야 한다 (실런 295d2915).
    finish_challenge_kind: str

    # approval-gate Design §2.1 ②: 워커 트레이스에서 건져 올린 승인 요청 신호.
    # last_worker_error 동형이지만 리셋하지 않는다 — 이 신호는 런을 끝내는
    # 종결 신호라서, supervisor 재진입 시 소진할 기회가 없다.
    # 빈 dict = 없음. RunAgentUseCase 가 최종 state 에서 읽어 영속한다.
    approval_pending: dict

    quality_gate_result: str

    # analysis-node-agent: 분석 노드 입력용 첨부(엑셀 파일 경로 등).
    # 예: [{"type": "excel", "file_path": "/tmp/x.xlsx", "user_id": "u1"}]
    attachments: list[dict]

    # analysis-chart-router: 분석 직후 라우터의 판단 결과.
    # "visualize" | "text" | ""(미판단). 후속 차트 처리 노드가 이 값을 소비.
    viz_decision: str

    # supervisor-chart-builder-node: chart_builder가 생성한 Chart.js config 리스트.
    # 각 항목 = ChartConfig.model_dump(exclude_none=True) (= 프론트 ChartPayload).
    charts: list[dict]

    # supervisor-chart-builder-node: 시각화 처리 완료 플래그.
    # True면 skip_workers가 분석 워커를 제외해 supervisor 재라우팅을 결정적으로 차단.
    visualization_done: bool

    # analysis-source-preservation: 엑셀 분기 원천 데이터(파싱 dict) 전달 채널.
    # [{"origin": worker_id, "kind": "raw_source", "excel": ExcelData.to_dict()}]
    # run_agent_use_case가 스냅샷 캡처에 소비.
    # excel-report-pivot-sources Design §3.8: replace → 워커 단위 누적 reducer.
    # 도구 결과 표 항목은 "source_type": "tool_table" (§3.7).
    analysis_source: Annotated[list[dict], merge_analysis_sources]
    # analysis-source-carryover §4 C-8: 이전 턴 원천이 셀 상한으로 보관되지 않았을 때
    # {"cells": N}. 없으면 None — 인벤토리가 재수집 안내에 쓴다.
    carried_sources_omitted: dict | None

    # image-generation-tool Design §3.2 / D-03: 이번 턴 생성 이미지 메타(바이트 없음).
    # [{file_id, filename, mime, width, height, prompt, mode}] — replace 시맨틱.
    # run_agent_use_case 가 답변 본문에 마크다운 이미지를 결정적으로 덧붙이는 데 소비.
    generated_images: list[dict]
    # FR-10: 이번 턴 생성 건수(상한 판정). 서브 그래프 결과는 부모가 합산한다.
    generated_image_count: int
    # D-09: 이 그래프의 턴당 상한. None 이면 컴파일러 설정값. 서브 그래프엔 절반.
    image_generation_max_per_turn: int | None

    # claude-agent-e2e-fixes Design §3.4: 같은 워커 연속 라우팅 추적.
    # 수퍼바이저가 라우팅할 때마다 갱신(워커 라우팅·강제 라우팅), 종료는 ("", 0).
    repeat_worker_id: str
    repeat_worker_count: int
