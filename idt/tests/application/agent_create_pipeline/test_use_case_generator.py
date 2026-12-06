"""파이프라인 CREATE 전 문서생성기 처리.

builder-doc-type-guard Design §6.1 (T-9) + Analysis G-1(Act-1):
논스톱 생성은 문서생성기가 골라지면 초안 UseCase 로 문서 유형을 채워 저장한다.
초안이 degraded 이거나 초안 UseCase 가 없으면 기존처럼 저장 전에 422.
"""
import pytest
from src.application.document_generator.schemas import (
    OutlineDraftResponse,
    OutlineSectionDto,
)
from src.domain.agent_create_pipeline.stages import PipelineStop
from src.domain.document_generator.exceptions import GenerationTypeRequiredError
from src.domain.tool_selection.schemas import ToolCandidate

from tests.application.agent_create_pipeline.test_use_case import (
    _drain,
    _outcome,
    _pipeline,
    _selection,
)

GENERATOR = "internal:document_generator"


class FakeOutlineUC:
    def __init__(self, response: OutlineDraftResponse) -> None:
        self.response = response
        self.calls: list = []

    async def execute(self, request, request_id) -> OutlineDraftResponse:
        self.calls.append(request)
        return self.response


def _draft(**kw) -> OutlineDraftResponse:
    base = dict(
        name="주간 보고서",
        description="주간 실적 요약",
        sections=[
            OutlineSectionDto(title="요약", guidance="핵심 3줄"),
            OutlineSectionDto(title="실적"),
            OutlineSectionDto(title="다음 주 계획"),
        ],
        output_format="docx",
    )
    base.update(kw)
    return OutlineDraftResponse(**base)


def _with_generator(outline=None):
    return _pipeline(
        candidates=(
            ToolCandidate(tool_id="internal:a", name="검색"),
            ToolCandidate(tool_id=GENERATOR, name="문서생성기"),
        ),
        selection=_selection(
            final=("internal:a", GENERATOR), selected=("internal:a", GENERATOR)
        ),
        outline=outline,
    )


async def test_generator_without_outline_use_case_fails_before_create() -> None:
    use_case, fakes = _with_generator()
    with pytest.raises(GenerationTypeRequiredError):
        await _drain(use_case)
    assert fakes["create"].calls == []


async def test_generator_draft_fills_generation_type_and_creates() -> None:
    outline = FakeOutlineUC(_draft())
    use_case, fakes = _with_generator(outline)
    outcome = _outcome(await _drain(use_case, user_request="x" * 1500))

    assert outcome.status != "failed"
    assert len(fakes["create"].calls) == 1
    gen = fakes["create"].calls[0].document_generation_type
    assert gen is not None
    assert gen.name == "주간 보고서"
    assert gen.description == "주간 실적 요약"
    assert [s.title for s in gen.sections] == ["요약", "실적", "다음 주 계획"]
    assert gen.sections[0].guidance == "핵심 3줄"
    assert gen.output_format == "docx"
    # 초안 요청은 서버 제한 길이로 잘라 보낸다.
    assert len(outline.calls) == 1
    assert len(outline.calls[0].user_request) == 1000


async def test_generator_draft_degraded_still_fails_before_create() -> None:
    outline = FakeOutlineUC(_draft(sections=[], degraded=True))
    use_case, fakes = _with_generator(outline)
    with pytest.raises(GenerationTypeRequiredError):
        await _drain(use_case)
    assert fakes["create"].calls == []


async def test_generator_draft_empty_name_uses_agent_name() -> None:
    outline = FakeOutlineUC(_draft(name=""))
    use_case, fakes = _with_generator(outline)
    await _drain(use_case, name="내 보고 에이전트")
    gen = fakes["create"].calls[0].document_generation_type
    assert gen.name == "내 보고 에이전트"


async def test_without_generator_draft_is_not_called() -> None:
    outline = FakeOutlineUC(_draft())
    use_case, fakes = _pipeline(outline=outline)
    await _drain(use_case)
    assert outline.calls == []
    assert fakes["create"].calls[0].document_generation_type is None


async def test_stop_points_are_not_blocked() -> None:
    """위저드는 PROMPT 에서 멈추고 스튜디오로 저장한다 — 정지 지점은 막지 않는다."""
    outline = FakeOutlineUC(_draft())
    use_case, fakes = _with_generator(outline)
    outcome = _outcome(await _drain(use_case, stop_after=PipelineStop.TOOLS))
    assert outcome.status == "tools_proposed"
    assert fakes["create"].calls == []
    assert outline.calls == []
