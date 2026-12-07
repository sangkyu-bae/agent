"""서브에이전트 결과 수집 — 마지막 메시지 1개가 아니라 워커 산출 전부를 부모에 넘긴다.

wizard-role-subagents module-5 SC-3: 공시·재무 담당이 find_corp → get_financials ×2 →
list_disclosures 를 불렀는데 마지막(공시 목록)만 부모에 전달돼 보고서에서 재무 수치가
사라졌다.
"""

from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from src.application.agent_builder.sub_agent_result import collect_sub_agent_answer

from tests.application.agent_builder.test_workflow_compiler_sub_agent import (
    _make_compiler_with_repo,
    _parent_state,
)


class TestCollectSubAgentAnswer:
    def test_여러_워커_산출을_모두_싣는다(self):
        msgs = [
            HumanMessage(content="[원 질문] 삼성전자"),
            AIMessage(content="고유번호 00126380", name="find_corp_worker"),
            AIMessage(content="매출액 300조", name="get_financials_worker"),
            AIMessage(content="공시 10건", name="list_disclosures_worker"),
        ]
        answer = collect_sub_agent_answer(msgs)
        assert "고유번호 00126380" in answer
        assert "매출액 300조" in answer
        assert "공시 10건" in answer
        # 순서는 실행 순서
        positions = [answer.index(k) for k in ("고유번호", "매출액", "공시 10건")]
        assert positions == sorted(positions)
        # 워커 구분 머리말
        assert "[get_financials_worker]" in answer

    def test_같은_워커를_다시_부르면_최신_결과만(self):
        msgs = [
            AIMessage(content="2024 매출", name="fin"),
            {"role": "user", "content": "[품질 피드백] 다시"},
            AIMessage(content="2025 매출", name="fin"),
        ]
        answer = collect_sub_agent_answer(msgs)
        assert "2025 매출" in answer
        assert "2024 매출" not in answer

    def test_같은_워커_다른_인자_호출도_최신만_남는다_대신_순서는_첫_등장(self):
        msgs = [
            AIMessage(content="a1", name="a"),
            AIMessage(content="b1", name="b"),
            AIMessage(content="a2", name="a"),
        ]
        answer = collect_sub_agent_answer(msgs)
        assert answer.index("a2") < answer.index("b1")

    def test_워커_하나면_머리말_없이_그대로(self):
        msgs = [HumanMessage(content="질문"), AIMessage(content="결과", name="w")]
        assert collect_sub_agent_answer(msgs) == "결과"

    def test_워커_산출이_없으면_마지막_메시지(self):
        msgs = [HumanMessage(content="질문"), AIMessage(content="직접 답")]
        assert collect_sub_agent_answer(msgs) == "직접 답"

    def test_빈_산출은_건너뛴다(self):
        msgs = [AIMessage(content="", name="a"), AIMessage(content="b결과", name="b")]
        assert collect_sub_agent_answer(msgs) == "b결과"

    def test_빈_목록(self):
        assert collect_sub_agent_answer([]) == ""


class TestWrapSubAgentUsesCollector:
    @pytest.mark.asyncio
    async def test_부모_메시지에_모든_워커_산출이_실린다(self):
        compiler, _ = _make_compiler_with_repo()
        graph = AsyncMock()
        graph.ainvoke.return_value = {
            "messages": [
                HumanMessage(content="[원 질문] 삼성전자"),
                AIMessage(content="매출액 300조", name="fin"),
                AIMessage(content="공시 10건", name="disc"),
            ],
            "token_usage": 7,
        }
        out = await compiler._wrap_sub_agent("sub_w", graph)(_parent_state())
        content = out["messages"][0].content
        assert "매출액 300조" in content and "공시 10건" in content
        assert out["messages"][0].name == "sub_w"
