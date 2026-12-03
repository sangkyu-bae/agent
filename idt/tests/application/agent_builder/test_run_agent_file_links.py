"""답변 확정 3경로의 파일 링크 보정.

answer-download-link-guard Design §3.2, T-5~T-10.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.errors import GraphRecursionError
from src.application.agent_builder.run_agent_use_case import (
    RunAgentUseCase,
    _StreamState,
)
from src.application.agent_builder.schemas import RunAgentRequest
from src.application.image_generation.answer_links import FILES_PATH_PREFIX as P
from src.domain.agent_run.value_objects import AgentRunEventType

from tests.application.agent_builder.test_agent_iteration_limit import (
    _collect,
    _make_agent,
    _make_llm_model,
    _make_stream_use_case,
)

XLSX = "a" * 32
IMG = "f" * 32
LINE = f"다운로드: [실적.xlsx]({P}{XLSX})"


def _turn(answer: str = "다시 만들었습니다.") -> list:
    return [
        HumanMessage(content="다시 만들어줘"),
        AIMessage(
            content=f"엑셀 「실적.xlsx」 생성 완료\n{LINE}", name="excel_export_worker",
        ),
        AIMessage(content=answer),
    ]


def _uc() -> RunAgentUseCase:
    uc = RunAgentUseCase.__new__(RunAgentUseCase)
    uc._tool_access_resolver = None
    uc._logger = MagicMock()
    return uc


class TestResolveAnswer:
    def test_missing_link_appended(self):  # T-5
        state = _StreamState()
        state.final_messages = _turn()
        answer, _ = _uc()._resolve_answer(state)
        assert answer == f"다시 만들었습니다.\n\n{LINE}"

    def test_link_already_present_unchanged(self):
        state = _StreamState()
        state.final_messages = _turn(f"다시 만들었습니다. [받기]({P}{XLSX})")
        answer, _ = _uc()._resolve_answer(state)
        assert answer == f"다시 만들었습니다. [받기]({P}{XLSX})"

    def test_approval_pending_notice_untouched(self):  # T-6
        state = _StreamState()
        state.final_messages = _turn()
        state.approval_pending = {"worker_id": "w", "tool_id": "t", "tool_args": {}}
        answer, _ = _uc()._resolve_answer(state)
        assert P not in answer

    def test_image_not_duplicated(self):  # T-7
        img = {"file_id": IMG, "filename": "g.png"}
        state = _StreamState()
        state.final_messages = [
            HumanMessage(content="배너"),
            AIMessage(
                content=(
                    f"이미지 생성 완료\n![g.png]({P}{IMG})\n"
                    f"다운로드: [g.png]({P}{IMG})"
                ),
                name="image_generate_worker",
            ),
            AIMessage(content="배너를 만들었습니다."),
        ]
        state.generated_images = [img]
        answer, _ = _uc()._resolve_answer(state)
        assert answer == f"배너를 만들었습니다.\n\n![g.png]({P}{IMG})"

    def test_log_count_matches_appended_lines(self):  # Act-1 G-1
        state = _StreamState()
        state.final_messages = _turn(f"파일 id {XLSX} 로 만들었습니다.")
        uc = _uc()
        answer, _ = uc._resolve_answer(state)
        assert answer.endswith(LINE)
        uc._logger.info.assert_any_call(
            "turn file links appended", count=1, file_ids=[XLSX],
        )

    def test_no_file_worker_unchanged(self):  # T-10
        state = _StreamState()
        state.final_messages = [HumanMessage(content="q"), AIMessage(content="그냥 답")]
        answer, _ = _uc()._resolve_answer(state)
        assert answer == "그냥 답"

    def test_failure_keeps_answer(self, monkeypatch):  # E-2
        from src.application.agent_builder import run_agent_use_case as mod

        def _boom(*_a, **_k):
            raise ValueError("x")

        monkeypatch.setattr(mod, "turn_file_links", _boom)
        state = _StreamState()
        state.final_messages = _turn()
        uc = _uc()
        answer, _ = uc._resolve_answer(state)
        assert answer == "다시 만들었습니다."
        uc._logger.warning.assert_called()


class TestDegradedCompletion:  # T-8
    @pytest.mark.asyncio
    async def test_degraded_answer_gets_link(self):
        def _factory(*args, **kwargs):
            async def _gen():
                yield {
                    "event": "on_chain_end", "name": "LangGraph",
                    "data": {"output": {"messages": _turn("부분 답변")}},
                    "metadata": {}, "run_id": "top",
                }
                raise GraphRecursionError("recursion limit hit")
            return _gen()

        agent = _make_agent()
        use_case, _, _ = _make_stream_use_case(agent, astream_gen=_factory)
        events = await _collect(
            use_case.stream(agent.id, RunAgentRequest(query="x", user_id="user-1"), "r")
        )
        answer = next(
            e for e in events if e.event_type == AgentRunEventType.ANSWER_COMPLETED
        )
        assert answer.payload["answer"] == f"부분 답변\n\n{LINE}"


class TestResumeGraph:  # T-9
    @pytest.mark.asyncio
    async def test_resumed_answer_gets_link(self):
        uc = _uc()
        uc._tracker = None
        uc._agent_skill_repo = None
        uc._memory_assembler = None
        uc._compiler = MagicMock()
        uc._compiler.compile = AsyncMock(return_value=MagicMock(
            ainvoke=AsyncMock(return_value={"messages": _turn("승인 후 완료")})
        ))
        uc._llm_model_repository = MagicMock()
        uc._llm_model_repository.find_by_id = AsyncMock(return_value=_make_llm_model())
        answer = await uc._resume_graph({}, _make_agent(), "req-1", subject_user_id="u")
        assert answer == f"승인 후 완료\n\n{LINE}"
