"""search_pipeline 단위 테스트 (search-node-query-pipeline Design §4-2).

rewrite → search → validate(루프) → compress 파이프라인을 Fake LLM/Tool로 검증.
"""
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from src.application.agent_builder.search_pipeline import (
    RewrittenQuery,
    SearchResultVerdict,
    create_search_pipeline_node,
    format_search_result,
    is_search_result,
    is_worker_output,
    latest_user_question,
)
from src.application.agent_run.step_tracking import STEP_OUTPUT_SUMMARY_KEY
from src.domain.agent_builder.policies import SearchPipelinePolicy


# ── Fakes ────────────────────────────────────────────────────────


class _StructuredRunner:
    def __init__(self, owner, schema):
        self._owner = owner
        self._schema = schema

    async def ainvoke(self, messages, config=None):
        self._owner.structured_calls.append((self._schema, messages))
        item = self._owner.structured_responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeLLM:
    """with_structured_output / ainvoke 응답을 큐로 제어하는 Fake."""

    def __init__(self, structured=None, invokes=None):
        self.structured_responses = list(structured or [])
        self.invoke_responses = list(invokes or [])
        self.structured_calls = []
        self.invoke_calls = []

    def with_structured_output(self, schema):
        return _StructuredRunner(self, schema)

    async def ainvoke(self, messages, config=None):
        self.invoke_calls.append(messages)
        item = self.invoke_responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return AIMessage(content=item)


class FakeTool:
    """ainvoke 응답/예외를 큐로 제어하고 받은 쿼리를 기록하는 Fake."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.queries = []

    async def ainvoke(self, payload):
        self.queries.append(payload["query"])
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _make_state(question="대한민국 2025년 실업률 그래프 그려줄래?", token_usage=0):
    return {
        "messages": [HumanMessage(content=question)],
        "token_usage": token_usage,
    }


def _make_node(llm, tool, threshold=4000, worker_id="w1"):
    return create_search_pipeline_node(
        worker_id=worker_id,
        tool=tool,
        pipeline_llm=llm,
        policy=SearchPipelinePolicy(compress_threshold=threshold),
        logger=MagicMock(),
    )


_RQ = RewrittenQuery(query="대한민국 2025년 월별 실업률 통계", reasoning="")
_OK = SearchResultVerdict(relevant=True)


def _bad(improved=""):
    return SearchResultVerdict(relevant=False, reason="무관", improved_query=improved)


# ── 규약 함수 ────────────────────────────────────────────────────


class TestMessageContract:
    def test_format_search_result_prefix(self):
        assert format_search_result("w1", "본문") == "[w1 검색결과]\n본문"

    def test_is_search_result_matches_formatted_message(self):
        msg = AIMessage(content=format_search_result("w1", "본문"), name="w1")
        assert is_search_result(msg) is True

    def test_is_search_result_rejects_dict_and_plain_ai(self):
        assert is_search_result({"role": "user", "content": "검색결과"}) is False
        assert is_search_result(AIMessage(content="그냥 답변", name="w1")) is False

    def test_is_worker_output(self):
        assert is_worker_output(AIMessage(content="x", name="w1")) is True
        assert is_worker_output(AIMessage(content="x")) is False
        assert is_worker_output({"role": "user", "content": "x"}) is False

    def test_latest_user_question_returns_last_human(self):
        messages = [
            HumanMessage(content="첫 질문"),
            AIMessage(content="답변"),
            HumanMessage(content="진짜 질문"),
        ]
        assert latest_user_question(messages) == "진짜 질문"

    def test_latest_user_question_skips_quality_feedback(self):
        """D5: 마지막 user 메시지가 quality_gate 피드백이면 건너뛴다."""
        messages = [
            HumanMessage(content="진짜 질문"),
            AIMessage(content="[w1 검색결과]\n빈약", name="w1"),
            HumanMessage(content="[품질검증 실패] 다시 생성해주세요. (재시도 1/2)"),
        ]
        assert latest_user_question(messages) == "진짜 질문"


# ── 파이프라인 본체 ──────────────────────────────────────────────


class TestHappyPath:
    @pytest.mark.asyncio
    async def test_single_pass(self):
        """정상 1회: rewrite → 검색 1회 → validate 통과."""
        llm = FakeLLM(structured=[_RQ, _OK])
        tool = FakeTool(["실업률 3.2%"])
        result = await _make_node(llm, tool)(_make_state())

        assert tool.queries == ["대한민국 2025년 월별 실업률 통계"]
        msg = result["messages"][0]
        assert isinstance(msg, AIMessage)
        assert msg.name == "w1"
        assert msg.content.startswith("[w1 검색결과]\n")
        assert "실업률 3.2%" in msg.content
        assert result["last_worker_id"] == "w1"

    @pytest.mark.asyncio
    async def test_token_usage_increases(self):
        llm = FakeLLM(structured=[_RQ, _OK])
        tool = FakeTool(["a" * 100])
        result = await _make_node(llm, tool)(_make_state(token_usage=50))
        assert result["token_usage"] >= 50 + 100 // 4

    @pytest.mark.asyncio
    async def test_step_summary_recorded(self):
        llm = FakeLLM(structured=[_RQ, _OK])
        tool = FakeTool(["결과"])
        result = await _make_node(llm, tool)(_make_state())
        summary = result[STEP_OUTPUT_SUMMARY_KEY]
        assert "attempts=1" in summary
        assert "compressed=False" in summary


class TestRetryLoop:
    @pytest.mark.asyncio
    async def test_invalid_result_triggers_resarch_with_improved_query(self):
        llm = FakeLLM(structured=[_RQ, _bad("개선 쿼리"), _OK])
        tool = FakeTool(["무관한 결과", "정확한 결과"])
        result = await _make_node(llm, tool)(_make_state())

        assert tool.queries == ["대한민국 2025년 월별 실업률 통계", "개선 쿼리"]
        assert "정확한 결과" in result["messages"][0].content
        assert "attempts=2" in result[STEP_OUTPUT_SUMMARY_KEY]

    @pytest.mark.asyncio
    async def test_exhaustion_uses_last_result_and_skips_final_validate(self):
        """D1: 3회 소진 — 검색 3회, validate는 2회만, 마지막 결과 채택."""
        llm = FakeLLM(structured=[_RQ, _bad("q2"), _bad("q3")])
        tool = FakeTool(["r1", "r2", "r3"])
        result = await _make_node(llm, tool)(_make_state())

        assert tool.queries == ["대한민국 2025년 월별 실업률 통계", "q2", "q3"]
        # rewrite 1 + validate 2 = structured 3회 (마지막 시도 validate 생략)
        assert len(llm.structured_calls) == 3
        assert "r3" in result["messages"][0].content

    @pytest.mark.asyncio
    async def test_empty_improved_query_reuses_previous(self):
        llm = FakeLLM(structured=[_RQ, _bad(improved=""), _OK])
        tool = FakeTool(["bad", "good"])
        await _make_node(llm, tool)(_make_state())
        assert tool.queries[1] == tool.queries[0]


class TestFallbacks:
    @pytest.mark.asyncio
    async def test_rewrite_failure_falls_back_to_question(self):
        llm = FakeLLM(structured=[RuntimeError("llm down"), _OK])
        tool = FakeTool(["결과"])
        question = "대한민국 2025년 실업률 그래프 그려줄래?"
        await _make_node(llm, tool)(_make_state(question))
        assert tool.queries == [question]

    @pytest.mark.asyncio
    async def test_rewrite_empty_query_falls_back_to_question(self):
        llm = FakeLLM(structured=[RewrittenQuery(query="  "), _OK])
        tool = FakeTool(["결과"])
        question = "원본 질문"
        await _make_node(llm, tool)(_make_state(question))
        assert tool.queries == [question]

    @pytest.mark.asyncio
    async def test_validate_failure_passes_through(self):
        """validate LLM 예외 → 통과 처리, 재검색 없음."""
        llm = FakeLLM(structured=[_RQ, RuntimeError("judge down")])
        tool = FakeTool(["결과"])
        result = await _make_node(llm, tool)(_make_state())
        assert len(tool.queries) == 1
        assert "결과" in result["messages"][0].content

    @pytest.mark.asyncio
    async def test_tool_error_retries_without_validate(self):
        """D4: 도구 예외 → validate 생략 즉시 재시도."""
        llm = FakeLLM(structured=[_RQ, _OK])
        tool = FakeTool([RuntimeError("timeout"), "복구된 결과"])
        result = await _make_node(llm, tool)(_make_state())
        assert len(tool.queries) == 2
        assert "복구된 결과" in result["messages"][0].content

    @pytest.mark.asyncio
    async def test_tool_error_exhaustion_returns_failure_message(self):
        llm = FakeLLM(structured=[_RQ])
        tool = FakeTool([RuntimeError("boom")] * 3)
        result = await _make_node(llm, tool)(_make_state())
        msg = result["messages"][0]
        assert "검색 실패" in msg.content
        assert "boom" in msg.content
        assert msg.content.startswith("[w1 검색결과]")


class TestCompression:
    @pytest.mark.asyncio
    async def test_long_result_is_compressed(self):
        llm = FakeLLM(structured=[_RQ, _OK], invokes=["압축본: 3.2%"])
        tool = FakeTool(["긴 결과 " * 100])
        result = await _make_node(llm, tool, threshold=50)(_make_state())
        assert len(llm.invoke_calls) == 1
        assert "압축본: 3.2%" in result["messages"][0].content
        assert "compressed=True" in result[STEP_OUTPUT_SUMMARY_KEY]

    @pytest.mark.asyncio
    async def test_short_result_is_not_compressed(self):
        llm = FakeLLM(structured=[_RQ, _OK], invokes=["호출되면 안 됨"])
        tool = FakeTool(["짧은 결과"])
        result = await _make_node(llm, tool, threshold=4000)(_make_state())
        assert llm.invoke_calls == []
        assert "짧은 결과" in result["messages"][0].content

    @pytest.mark.asyncio
    async def test_compress_failure_keeps_original(self):
        llm = FakeLLM(structured=[_RQ, _OK], invokes=[RuntimeError("down")])
        original = "원문 결과 " * 100
        tool = FakeTool([original])
        result = await _make_node(llm, tool, threshold=50)(_make_state())
        assert original.strip() in result["messages"][0].content

    @pytest.mark.asyncio
    async def test_failed_search_is_not_compressed(self):
        """검색 실패 메시지는 압축 대상이 아니다."""
        llm = FakeLLM(structured=[_RQ], invokes=["호출되면 안 됨"])
        tool = FakeTool([RuntimeError("x" * 200)] * 3)
        await _make_node(llm, tool, threshold=50)(_make_state())
        assert llm.invoke_calls == []


class TestRewriteInput:
    @pytest.mark.asyncio
    async def test_question_extracted_when_last_message_is_feedback(self):
        """D5: 마지막 메시지가 quality_gate 피드백이어도 진짜 질문으로 rewrite."""
        llm = FakeLLM(structured=[_RQ, _OK])
        tool = FakeTool(["결과"])
        state = {
            "messages": [
                HumanMessage(content="진짜 질문"),
                AIMessage(content="[w1 검색결과]\n빈약", name="w1"),
                HumanMessage(content="[품질검증 실패] 다시 생성해주세요."),
            ],
            "token_usage": 0,
        }
        await _make_node(llm, tool)(state)

        _, rewrite_messages = llm.structured_calls[0]
        user_content = rewrite_messages[-1]["content"]
        assert "진짜 질문" in user_content
        # 워커 산출물은 rewrite 맥락에서 제외
        assert "빈약" not in user_content


class TestUserContextInjection:
    """rag-auth-filter-fix D5/D6: 사용자 컨텍스트 블록 주입."""

    _BLOCK = (
        "[현재 사용자 정보]\n- 이름: 배상규\n- 부서: 테스트1\n- 역할: 관리자\n\n"
        "사용자가 '나', '내', '본인'이라고 말하면 위 사용자를 의미합니다.\n\n---\n\n"
    )

    def _node(self, llm, tool, block):
        return create_search_pipeline_node(
            worker_id="w1",
            tool=tool,
            pipeline_llm=llm,
            policy=SearchPipelinePolicy(compress_threshold=10),
            logger=MagicMock(),
            user_context_block=block,
        )

    @pytest.mark.asyncio
    async def test_block_prepended_to_all_llm_stages(self):
        """rewrite/validate/compress 3단계 system 프롬프트 모두에 블록 포함."""
        llm = FakeLLM(structured=[_RQ, _OK], invokes=["압축 결과"])
        tool = FakeTool(["긴 검색 결과 본문입니다. 압축 임계 초과."])
        await self._node(llm, tool, self._BLOCK)(
            _make_state("나의 휴가 남은 개수 그래프로 보여줘")
        )

        for _, messages in llm.structured_calls:  # rewrite + validate
            assert messages[0]["content"].startswith(self._BLOCK)
        assert llm.invoke_calls[0][0]["content"].startswith(self._BLOCK)  # compress

    @pytest.mark.asyncio
    async def test_empty_block_keeps_prompts_identical(self):
        """빈 블록(기본값)이면 기존 프롬프트와 동일 — 하위호환."""
        from src.application.agent_builder.search_pipeline import (
            REWRITE_SYSTEM_PROMPT,
        )

        llm = FakeLLM(structured=[_RQ, _OK])
        tool = FakeTool(["결과"])
        await _make_node(llm, tool)(_make_state())

        _, rewrite_messages = llm.structured_calls[0]
        assert rewrite_messages[0]["content"] == REWRITE_SYSTEM_PROMPT

    def test_rewrite_prompt_has_first_person_rule(self):
        """D6: 1인칭 치환 규칙과 개인 데이터 한정 문구가 프롬프트에 존재."""
        from src.application.agent_builder.search_pipeline import (
            REWRITE_SYSTEM_PROMPT,
        )

        assert "'나', '내', '본인'" in REWRITE_SYSTEM_PROMPT
        assert "사용자 이름" in REWRITE_SYSTEM_PROMPT
        assert "배상규" in REWRITE_SYSTEM_PROMPT  # 휴가 질문 치환 예시


class TestDatetimeBlockInjection:
    """runtime-datetime-context D4 (FR-05a): 날짜 블록 → rewrite/validate/compress."""

    _DT = "[현재 날짜]\n- 2026-08-25 (화)\n\n지침\n\n---\n\n"
    _USER = "[현재 사용자 정보]\n- 이름: 배상규\n\n---\n\n"

    def _node(self, llm, tool, **kw):
        return create_search_pipeline_node(
            worker_id="w1", tool=tool, pipeline_llm=llm,
            policy=SearchPipelinePolicy(compress_threshold=10),
            logger=MagicMock(), **kw,
        )

    @pytest.mark.asyncio
    async def test_datetime_block_prepended_to_all_llm_stages(self):
        llm = FakeLLM(structured=[_RQ, _OK], invokes=["압축 결과"])
        tool = FakeTool(["긴 검색 결과 본문입니다. 압축 임계 초과."])
        await self._node(llm, tool, datetime_block=self._DT)(
            _make_state("천안 오늘 날씨 알려줘")
        )
        for _, messages in llm.structured_calls:  # rewrite + validate
            assert messages[0]["content"].startswith(self._DT)
        assert llm.invoke_calls[0][0]["content"].startswith(self._DT)  # compress

    @pytest.mark.asyncio
    async def test_datetime_precedes_user_context(self):
        """블록 순서: 날짜 → 사용자 → 본문 (Design 결정)."""
        llm = FakeLLM(structured=[_RQ, _OK], invokes=["압축"])
        tool = FakeTool(["긴 검색 결과 본문입니다. 압축 임계 초과."])
        await self._node(
            llm, tool, datetime_block=self._DT, user_context_block=self._USER,
        )(_make_state("내 휴가 오늘 기준으로"))
        _, rewrite_messages = llm.structured_calls[0]
        assert rewrite_messages[0]["content"].startswith(self._DT + self._USER)

    @pytest.mark.asyncio
    async def test_default_empty_keeps_prompts_identical(self):
        from src.application.agent_builder.search_pipeline import (
            REWRITE_SYSTEM_PROMPT,
        )

        llm = FakeLLM(structured=[_RQ, _OK])
        tool = FakeTool(["짧은 결과"])
        await self._node(llm, tool)(_make_state("q"))
        _, rewrite_messages = llm.structured_calls[0]
        assert rewrite_messages[0]["content"] == REWRITE_SYSTEM_PROMPT
