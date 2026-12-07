"""GenerationTypeRequirementPolicy — 문서생성기 문서 유형 필수 판정.

builder-doc-type-guard Design §6.2 (T-5, T-6).
"""
import pytest
from src.domain.document_generator.exceptions import GenerationTypeRequiredError
from src.domain.document_generator.policies import (
    GENERATION_TYPE_REQUIRED_CODE,
    GenerationTypeRequirementPolicy,
)


class TestValidateCreate:
    @pytest.mark.parametrize(
        "tool_ids",
        [["document_generator"], ["internal:document_generator", "tavily_search"]],
    )
    def test_generator_without_type_rejected(self, tool_ids):
        with pytest.raises(GenerationTypeRequiredError) as exc:
            GenerationTypeRequirementPolicy.validate_create(tool_ids, False)
        assert str(exc.value).startswith(GENERATION_TYPE_REQUIRED_CODE)

    def test_generator_with_type_passes(self):
        GenerationTypeRequirementPolicy.validate_create(["document_generator"], True)

    def test_no_generator_passes(self):
        GenerationTypeRequirementPolicy.validate_create(["tavily_search"], False)

    def test_error_is_value_error_for_router_mapping(self):
        """라우터 기존 except ValueError → 422 매핑에 편승."""
        assert issubclass(GenerationTypeRequiredError, ValueError)

    def test_message_avoids_other_status_keywords(self):
        """save_error_http_exception 의 404/409 키워드에 걸리지 않는다."""
        with pytest.raises(GenerationTypeRequiredError) as exc:
            GenerationTypeRequirementPolicy.validate_create(
                ["document_generator"], False
            )
        msg = str(exc.value)
        assert "찾을 수 없" not in msg
        assert "최대" not in msg
        assert "이미 부착" not in msg


class TestValidateUpdate:
    def test_newly_attached_without_type_rejected(self):
        with pytest.raises(GenerationTypeRequiredError):
            GenerationTypeRequirementPolicy.validate_update(
                ["tavily_search"],
                ["internal:tavily_search", "internal:document_generator"],
                False,
            )

    def test_newly_attached_with_type_passes(self):
        GenerationTypeRequirementPolicy.validate_update(
            ["tavily_search"], ["internal:document_generator"], True
        )

    def test_previously_attached_without_type_passes(self):
        """기존 보유 에이전트는 문서 유형이 없어도 다른 수정 허용 (Plan FR-08/SC-5)."""
        GenerationTypeRequirementPolicy.validate_update(
            ["document_generator"], ["internal:document_generator"], False
        )

    def test_removed_generator_passes(self):
        GenerationTypeRequirementPolicy.validate_update(
            ["document_generator"], ["internal:tavily_search"], False
        )
