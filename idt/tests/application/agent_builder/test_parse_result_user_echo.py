"""_parse_result 가 사용자 메시지를 답으로 돌려주지 않는다.

2026-11-30 시장 분석 회차: 답 없이 끝난 런에서 messages[-1] 이 사용자 요청이라
요청문이 그대로 '답'이 됐다. 마지막 메시지가 사용자 것이면 답은 빈 문자열이다.
"""
from langchain_core.messages import AIMessage, HumanMessage
from src.application.agent_builder.run_agent_use_case import RunAgentUseCase


def _parse(messages):
    uc = RunAgentUseCase.__new__(RunAgentUseCase)
    return uc._parse_result({"messages": messages})


def test_assistant_last_message_is_the_answer():
    answer, _ = _parse([HumanMessage(content="질문"), AIMessage(content="답")])
    assert answer == "답"


def test_user_last_message_is_not_returned_as_answer():
    answer, _ = _parse([HumanMessage(content="'수급'을(를) 작성하라. [참고 자료]")])
    assert answer == ""


def test_dict_user_message_is_not_returned_as_answer():
    answer, _ = _parse([{"role": "user", "content": "요청문"}])
    assert answer == ""


def test_empty_messages():
    assert _parse([]) == ("", [])
