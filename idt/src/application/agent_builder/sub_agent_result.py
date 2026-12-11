"""서브에이전트 결과 수집 — 하위 그래프가 만든 워커 산출을 모두 부모에 넘긴다.

wizard-role-subagents module-5 SC-3: 하위 그래프에는 final_answer 노드가 없어
(final-answer-node D4 — 토큰 이중 정제 방지) 예전에는 마지막 메시지 1개만 부모에
돌려줬다. 도구를 여러 번 부르는 하위(공시·재무 담당: find_corp → get_financials →
list_disclosures)는 마지막 도구 결과만 남아 재무 수치가 사라졌다.

LLM 요약을 새로 넣지 않고 워커 산출을 그대로 이어 붙인다 — 부모가 같은 도구를
직접 불렀을 때와 같은 정보량이고, D4 의 "원시 결과 그대로" 원칙도 지킨다.
"""

from typing import Any

from src.application.agent_builder.message_content import message_text


def _worker_name(msg: Any) -> str:
    """워커 산출(AIMessage, name 있음)이면 워커 이름, 아니면 빈 문자열."""
    if isinstance(msg, dict):
        return ""
    if getattr(msg, "type", None) != "ai":
        return ""
    return getattr(msg, "name", None) or ""


def collect_sub_agent_answer(messages: list[Any]) -> str:
    """하위 그래프 메시지 → 부모에 넘길 답 본문.

    - 워커 산출이 있으면 워커별 최신 결과를 첫 등장 순서로 모은다
      (품질 재시도 중복 제거).
      워커가 둘 이상이면 `[워커]` 머리말로 구분한다.
    - 워커 산출이 없으면(supervisor 직답) 예전처럼 마지막 메시지.
    """
    parts = collect_sub_agent_parts(messages)
    if not parts:
        return message_text(messages[-1]) if messages else ""
    if len(parts) == 1:
        return parts[0][1]
    return "\n\n".join(f"[{name}]\n{text}" for name, text in parts)


def collect_sub_agent_parts(messages: list[Any]) -> list[tuple[str, str]]:
    """워커별 최신 산출 [(워커, 본문)] — 첫 등장 순서, 품질 재시도 중복 제거.

    sub-agent-handoff-quality §3.3: 요약 실패 시 담당별로 앞·뒤를 보존해
    자르려면 이어 붙이기 전의 담당별 본문이 필요하다.
    """
    latest: dict[str, str] = {}
    for msg in messages:
        name = _worker_name(msg)
        if not name:
            continue
        text = message_text(msg).strip()
        if text:
            latest[name] = text
    return list(latest.items())
