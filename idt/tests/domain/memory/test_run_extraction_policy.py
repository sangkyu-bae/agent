"""에이전트 런 메모리 후보 추출 대상 판정.

agent-run-memory-extraction Design §4.1 (T-1~7).
"""
import pytest
from src.domain.memory.run_extraction_policy import AgentRunMemoryExtractionPolicy

_OK = dict(
    inject_memory=True,
    include_user_context=True,
    persist_conversation=True,
    approval_pending=False,
    limit_reached=False,
    answer="부서 기준으로 정리했습니다.",
)


def test_t1_all_conditions_met() -> None:
    assert AgentRunMemoryExtractionPolicy.should_extract(**_OK) is True


@pytest.mark.parametrize(
    "override",
    [
        {"inject_memory": False},  # T-2 웹훅·스케줄 등 대화 라우트 아님
        {"include_user_context": False},  # T-3 에이전트가 사용자 맥락을 끔
        {"persist_conversation": False},  # T-4 대화 저장 안 하는 턴(평가 등)
        {"approval_pending": True},  # T-5 승인 대기 안내문
        {"limit_reached": True},  # T-6 반복 한도 도달
        {"answer": ""},  # T-7 빈 답변
        {"answer": "   \n "},  # T-7 공백 답변
    ],
)
def test_t2_to_t7_excluded_turns(override: dict) -> None:
    assert AgentRunMemoryExtractionPolicy.should_extract(**{**_OK, **override}) is False
