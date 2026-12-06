"""PipelinePolicy.validate_generator_tools — builder-doc-type-guard Design §6.1 (T-9).

파이프라인은 문서 유형을 받지 않으므로 문서생성기가 확정 목록에 있으면
저장 전에 거부한다.
"""
import pytest
from src.domain.agent_create_pipeline.policies import PipelinePolicy
from src.domain.document_generator.exceptions import GenerationTypeRequiredError


def test_generator_in_tools_rejected():
    with pytest.raises(GenerationTypeRequiredError):
        PipelinePolicy.validate_generator_tools(
            ("internal:a", "internal:document_generator"), has_generation_type=False
        )


def test_without_generator_passes():
    PipelinePolicy.validate_generator_tools(("internal:a",), has_generation_type=False)
