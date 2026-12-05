"""WorkflowCompiler — 생성기 근거 할당 연결 테스트.

Design Ref: document-generator-evidence-budget §4, §8.3 (A-1~A-6, C-1).
기존 노드 테스트 헬퍼는 정책을 주입하지 않는다 → 기본 정책(20,000자)이 켜져
있음도 함께 검증된다.
"""

import inspect
import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from src.application.agent_builder.workflow_compiler import WorkflowCompiler
from src.domain.agent_builder.evidence_budget_policy import EvidenceBudgetPolicy
from src.domain.excel_generator.schemas import SmallSheet, TableComputeResult
from src.domain.llm.interfaces import LLMFactoryInterface

from tests.application.agent_builder import test_table_compute_node as tc
from tests.application.agent_builder import test_workflow_compiler_docgen as docgen
from tests.application.agent_builder import (
    test_workflow_compiler_document_extractor as extractor,
)
from tests.application.agent_builder import test_workflow_compiler_excelgen as excelgen
from tests.application.agent_builder import test_workflow_compiler_presentation as pres

DEFAULT_MAX = EvidenceBudgetPolicy().max_chars
BIG = 15000  # 기본 상한(20,000)을 넘기는 재무 본문 길이
WORKERS = (
    "find_corp_worker",
    "list_disclosures_worker",
    "get_financials_worker",
    "get_quote_worker",
    "get_price_history_worker",
)


def _big_messages() -> list:
    """삼성전자 재현 모양(워커 5개, Design §8.3 A-1).

    앞 워커(공시)가 상한을 다 쓰던 모양 — 뒤 워커가 핵심 값을 가진다.
    주가 이력은 오래된 순이라 마지막 봉(BAR_LAST)이 최신 값이다.
    """
    disclosures = [{"date": f"d{i:05d}", "title": "공시" * 10} for i in range(400)]
    bars = [{"ts": f"BAR_{i:04d}", "close": "200000"} for i in range(300)]
    bars[-1]["ts"] = "BAR_LAST"
    return [
        HumanMessage(content="삼성전자 보고서 써줘"),
        AIMessage(content='{\n  "symbol": "005930"\n}', name=WORKERS[0]),
        AIMessage(
            content=json.dumps({"items": disclosures}, ensure_ascii=False, indent=2),
            name=WORKERS[1],
        ),
        AIMessage(content="재무 " * (BIG // 3), name=WORKERS[2]),
        AIMessage(content="현재가 190900 원", name=WORKERS[3]),
        AIMessage(content=json.dumps({"bars": bars}, indent=2), name=WORKERS[4]),
    ]


def _compiler(policy=None, logger=None) -> WorkflowCompiler:
    llm_factory = MagicMock(spec=LLMFactoryInterface)
    return WorkflowCompiler(
        tool_factory=MagicMock(),
        llm_factory=llm_factory,
        logger=logger or MagicMock(),
        evidence_budget_policy=policy,
    )


def _assert_budgeted(evidence: str) -> None:
    assert len(evidence) <= DEFAULT_MAX
    for name in WORKERS:
        assert f"[{name}]" in evidence
    assert "190900" in evidence
    assert "BAR_LAST" in evidence  # 오래된 순 시계열의 최신 값이 남는다
    assert "생략" in evidence


class TestSplitBudgetedContext:
    def test_a1_all_workers_within_budget(self):
        evidence, conversation = _compiler()._split_budgeted_context(
            _big_messages(), "req"
        )
        _assert_budgeted(evidence)
        assert "보고서 써줘" in conversation

    def test_a2_under_budget_plain_text_same_as_legacy(self):
        messages = [
            HumanMessage(content="질문"),
            AIMessage(content="[검색결과]\n근거 하나", name="search_worker"),
            AIMessage(content="분석 결과", name="analysis_worker"),
        ]
        assert _compiler()._split_budgeted_context(messages, "req") == (
            WorkflowCompiler._split_fill_context(messages)
        )

    def test_a3_logs_counts_without_body(self):
        logger = MagicMock()
        _compiler(logger=logger)._split_budgeted_context(_big_messages(), "req-1")
        calls = [
            c
            for c in logger.info.call_args_list
            if c.args and c.args[0] == "evidence_budget_applied"
        ]
        assert len(calls) == 1
        kwargs = calls[0].kwargs
        assert kwargs["request_id"] == "req-1"
        assert kwargs["worker_count"] == len(WORKERS)
        assert kwargs["truncated"] is True
        assert kwargs["kept_chars"] <= DEFAULT_MAX
        assert "190900" not in repr(kwargs)
        assert [i["name"] for i in kwargs["items"]] == list(WORKERS)
        # Act-1 G-6: 본문 기준 단위로 압축 전·후·반영을 비교할 수 있다
        assert kwargs["original_chars"] >= kwargs["compacted_chars"]
        assert kwargs["compacted_chars"] > kwargs["kept_body_chars"]
        assert all(
            {"original", "compacted", "kept", "truncated"} <= set(i)
            for i in kwargs["items"]
        )

    def test_a3_no_log_without_workers(self):
        logger = MagicMock()
        _compiler(logger=logger)._split_budgeted_context(
            [HumanMessage(content="q")], "r"
        )
        assert not [
            c
            for c in logger.info.call_args_list
            if c.args and c.args[0] == "evidence_budget_applied"
        ]

    def test_injected_policy_is_used(self):
        evidence, _ = _compiler(
            EvidenceBudgetPolicy(max_chars=500)
        )._split_budgeted_context(
            _big_messages(),
            "req",
        )
        assert len(evidence) <= 500


class TestNodesUseBudget:
    @pytest.mark.asyncio
    async def test_a4_document_generator(self):
        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=docgen._gen_type())
        generator = MagicMock()
        generator.generate = AsyncMock(side_effect=RuntimeError("stop"))
        node = docgen._compiler(
            type_repo=repo, generator=generator
        )._create_document_generator_node(
            MagicMock(),
            docgen._worker(),
            auth_ctx=None,
            request_id="req",
        )
        with pytest.raises(RuntimeError):
            await node(docgen._state(_big_messages()))
        _assert_budgeted(generator.generate.call_args.kwargs["evidence_block"])

    @pytest.mark.asyncio
    async def test_a5_excel_generator(self):
        generator = MagicMock()
        generator.generate = AsyncMock(return_value=excelgen._result())
        node = excelgen._compiler(generator=generator)._create_excel_generator_node(
            MagicMock(),
            excelgen._worker(),
            auth_ctx=None,
            request_id="req",
        )
        await node(excelgen._state(_big_messages()))
        _assert_budgeted(generator.generate.call_args.kwargs["evidence_block"])

    @pytest.mark.asyncio
    async def test_a5_table_compute(self):
        generator = MagicMock()
        generator.compute = AsyncMock(
            return_value=TableComputeResult(
                sheets=(SmallSheet(name="s", columns=("a",), rows=(("1",),)),),
                cut_sheets=(),
                total_rows={"s": 1},
            )
        )
        node = excelgen._compiler(generator=generator)._create_table_compute_node(
            MagicMock(),
            tc._compute_worker(),
            auth_ctx=None,
            request_id="req",
        )
        await node(excelgen._state(_big_messages()))
        _assert_budgeted(generator.compute.call_args.kwargs["evidence_block"])

    @pytest.mark.asyncio
    async def test_a5_presentation_generator(self):
        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=pres._bp())
        repo.load_assets = AsyncMock(return_value={})
        generator = MagicMock()
        generator.generate = AsyncMock(return_value=pres._result())
        node = pres._compiler(repo, generator)._create_presentation_generator_node(
            "LLM",
            pres._worker(),
            auth_ctx=MagicMock(user_id=1),
            request_id="req",
        )
        await node(pres._state(_big_messages()))
        _assert_budgeted(generator.generate.call_args.kwargs["evidence_block"])

    @pytest.mark.asyncio
    async def test_a6_document_extractor_unchanged(self):
        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=extractor._template())
        composer = MagicMock()
        composer.compose = AsyncMock(side_effect=RuntimeError("stop"))
        node = extractor._compiler(
            template_repo=repo, composer=composer
        )._create_document_extractor_node(
            MagicMock(),
            extractor._worker(),
            auth_ctx=None,
            request_id="req",
        )
        messages = _big_messages()
        with pytest.raises(RuntimeError):
            await node(extractor._state(messages))
        expected, _ = WorkflowCompiler._split_fill_context(messages)
        assert composer.compose.call_args.kwargs["evidence_block"] == expected


class TestContract:
    BUDGETED = (
        "_create_document_generator_node",
        "_create_excel_generator_node",
        "_create_table_compute_node",
        "_create_presentation_generator_node",
    )
    LEGACY = ("_create_document_extractor_node", "_draft_image_request")

    @pytest.mark.parametrize("method", BUDGETED)
    def test_c1_generator_nodes_use_budgeted_context(self, method):
        source = inspect.getsource(getattr(WorkflowCompiler, method))
        assert "_split_budgeted_context(" in source
        assert "_split_fill_context(" not in source

    @pytest.mark.parametrize("method", LEGACY)
    def test_c1_out_of_scope_nodes_keep_legacy(self, method):
        source = inspect.getsource(getattr(WorkflowCompiler, method))
        assert "_split_fill_context(" in source
        assert "_split_budgeted_context(" not in source


def test_main_injects_policy_with_generator_setting():
    """FR-09 (Act-1 G-5): 운영 조립이 생성기 3종과 같은 상한 키를 넘긴다.

    main.py import 는 앱 전체 조립이라 무겁다 → 소스에서 WorkflowCompiler 호출
    블록만 잘라 확인한다.
    """
    from pathlib import Path

    source = Path("src/api/main.py").read_text(encoding="utf-8")
    start = source.index("workflow_compiler = WorkflowCompiler(")
    block = source[start : source.index("\n    )\n", start)]
    assert "evidence_budget_policy=EvidenceBudgetPolicy(" in block
    assert "max_chars=settings.document_generator_llm_input_max_chars" in block
