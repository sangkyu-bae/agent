"""OutlineDraftPolicy — 문서 유형 초안 정리·출력 형식 추론.

builder-doc-type-guard Design §3.1 / §8.2 (T-1, T-2).
"""
import pytest
from src.domain.document_generator.outline import (
    MAX_DRAFT_SECTIONS,
    OutlineDraftPolicy,
)
from src.domain.document_generator.policies import SectionPolicy


class TestNormalizeSections:
    def test_drops_blank_titles_and_strips(self):
        sections = OutlineDraftPolicy.normalize_sections(
            [("  개요 ", " 요약 "), ("", "지침만"), ("   ", "x"), ("본문", "")]
        )
        assert [(s.title, s.guidance) for s in sections] == [
            ("개요", "요약"), ("본문", ""),
        ]

    def test_dedupes_titles_keeping_first(self):
        sections = OutlineDraftPolicy.normalize_sections(
            [("개요", "a"), ("개요", "b"), ("결론", "c")]
        )
        assert [(s.title, s.guidance) for s in sections] == [
            ("개요", "a"), ("결론", "c"),
        ]

    def test_clamps_lengths(self):
        sections = OutlineDraftPolicy.normalize_sections([("가" * 150, "나" * 700)])
        assert len(sections[0].title) == 100
        assert len(sections[0].guidance) == 500

    def test_caps_section_count(self):
        raw = [(f"섹션{i}", "") for i in range(MAX_DRAFT_SECTIONS + 5)]
        assert len(OutlineDraftPolicy.normalize_sections(raw)) == MAX_DRAFT_SECTIONS

    def test_result_passes_save_policy(self):
        """초안은 그대로 저장해도 SectionPolicy 를 통과해야 한다."""
        sections = OutlineDraftPolicy.normalize_sections(
            [("개요", "a" * 600), ("개요", "dup"), ("결론", "")]
        )
        SectionPolicy.validate(list(sections))


class TestInferOutputFormat:
    @pytest.mark.parametrize(
        "text",
        ["Word 보고서로 만들어줘", "워드 파일", "docx로", "결과는 WORD"],
    )
    def test_word_keywords_docx(self, text):
        assert OutlineDraftPolicy.infer_output_format(text) == "docx"

    @pytest.mark.parametrize("text", ["PDF로 저장", "pdf 보고서", "피디에프로"])
    def test_pdf_keywords(self, text):
        assert OutlineDraftPolicy.infer_output_format(text) == "pdf"

    @pytest.mark.parametrize("text", ["보고서 작성", "Word 또는 PDF"])
    def test_none_or_both_defaults_docx(self, text):
        assert OutlineDraftPolicy.infer_output_format(text) == "docx"


class TestClampText:
    def test_name_and_description_clamped(self):
        assert len(OutlineDraftPolicy.clamp_name("가" * 150)) == 100
        assert len(OutlineDraftPolicy.clamp_description("나" * 700)) == 500
        assert OutlineDraftPolicy.clamp_name("  보고서 ") == "보고서"
