"""에이전트 런 1턴이 메모리 후보 추출 대상인지 판정한다.

Design Ref: agent-run-memory-extraction §4.1 — 판정은 이 순수 함수 하나로 모은다.
- inject_memory: 대화 라우트(WS·REST·SSE)만 True. 웹훅·백그라운드·스케줄은 False
  (fail-closed) — 외부 발송 결과가 사용자 메모리 후보가 되지 않게 한다.
- include_user_context: 에이전트가 사용자 맥락을 끄면 주입도 추출도 하지 않는다.
- 승인 대기·반복 한도 도달 답변은 안내문이라 사용자 선호를 담지 않는다.
가드 차단·실패·취소 턴은 정상 분기에 도달하지 않아 판정 대상이 아니다.
"""


class AgentRunMemoryExtractionPolicy:
    @staticmethod
    def should_extract(
        *,
        inject_memory: bool,
        include_user_context: bool,
        persist_conversation: bool,
        approval_pending: bool,
        limit_reached: bool,
        answer: str,
    ) -> bool:
        return bool(
            inject_memory
            and include_user_context
            and persist_conversation
            and not approval_pending
            and not limit_reached
            and (answer or "").strip()
        )
