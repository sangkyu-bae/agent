"""채팅 본문 토큰 범위 — 최상위 답변 노드의 LLM 토큰만 사람에게 흘린다.

Design Ref: run-stream-subagent-noise §2.2 — 워커·하위 에이전트 LLM 출력(도구 결과
JSON 등)은 실행 내부 산출이라 채팅 본문에 내보내지 않는다. 최종 답변은 어느 경로든
ANSWER_COMPLETED 로 도착한다.

하위 에이전트 그래프는 부모 워커 노드 안에서 실행되어 콜백이 부모 스트림으로 올라온다.
LangGraph 는 중첩 실행의 `langgraph_checkpoint_ns` 를 "부모노드:id|자식노드:id" 로
남긴다(실측: T-5). `checkpoint_ns` 는 부모 값만 담아 중첩을 구분하지 못한다.
"""

from src.application.agent_builder.direct_answer_node import DIRECT_ANSWER_NODE

FINAL_ANSWER_NODE = "final_answer"

CHAT_ANSWER_NODES = frozenset({FINAL_ANSWER_NODE, DIRECT_ANSWER_NODE})

_NS_KEY = "langgraph_checkpoint_ns"
_NS_SEPARATOR = "|"


def is_chat_answer_stream(raw: dict) -> bool:
    """astream_events(v2) 의 on_chat_model_stream 이 채팅 본문 토큰인지."""
    metadata = raw.get("metadata")
    if not isinstance(metadata, dict):
        return False
    if metadata.get("langgraph_node") not in CHAT_ANSWER_NODES:
        return False
    namespace = metadata.get(_NS_KEY)
    # 메타 누락 시 최상위로 본다 — 노드 이름 판정은 이미 통과했다.
    if not isinstance(namespace, str):
        return True
    return _NS_SEPARATOR not in namespace
