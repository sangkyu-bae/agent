"""document_extractor 도메인 정책 단위 테스트 (Design §2-2).

파일 검증 · 슬롯 규칙 · 토큰 정합 · MAX_REGEN · GB6 공란 판정 — 전부 순수 규칙.
"""
import pytest

from src.domain.document_extractor.exceptions import (
    DocumentTooLargeError,
    InvalidDocumentError,
    InvalidSlotError,
    RegenLimitExceededError,
    TemplateTokenMismatchError,
)
from src.domain.document_extractor.policies import (
    DocumentFilePolicy,
    HiddenBlockPolicy,
    HtmlSanitizePolicy,
    RegenPolicy,
    SlotGroupPolicy,
    SlotPolicy,
    SlotValuePolicy,
    TemplateTokenPolicy,
    UnfilledSlotPolicy,
)
from src.domain.document_extractor.schemas import TemplateSlot


def _slot(key="loan_amount", label="여신금액", slot_type="value", **kwargs):
    return TemplateSlot(key=key, label=label, slot_type=slot_type, **kwargs)


class TestDocumentFilePolicy:
    def test_resolve_format_pdf(self):
        assert DocumentFilePolicy.resolve_format("여신심의서.PDF") == "pdf"

    def test_resolve_format_docx(self):
        assert DocumentFilePolicy.resolve_format("form.docx") == "docx"

    def test_unsupported_extension_rejected(self):
        with pytest.raises(InvalidDocumentError):
            DocumentFilePolicy.resolve_format("scan.hwp")

    def test_no_extension_rejected(self):
        with pytest.raises(InvalidDocumentError):
            DocumentFilePolicy.resolve_format("noext")

    def test_validate_returns_format(self):
        fmt = DocumentFilePolicy.validate("a.pdf", size_bytes=100, max_file_mb=20)
        assert fmt == "pdf"

    def test_empty_file_rejected(self):
        with pytest.raises(InvalidDocumentError):
            DocumentFilePolicy.validate("a.pdf", size_bytes=0, max_file_mb=20)

    def test_oversize_rejected(self):
        with pytest.raises(DocumentTooLargeError):
            DocumentFilePolicy.validate(
                "a.pdf", size_bytes=2 * 1024 * 1024, max_file_mb=1
            )


class TestSlotPolicy:
    def test_valid_slots_pass(self):
        SlotPolicy.validate([_slot(), _slot(key="opinion", slot_type="generated")])

    def test_empty_slots_rejected(self):
        with pytest.raises(InvalidSlotError):
            SlotPolicy.validate([])

    def test_max_slots_exceeded(self):
        slots = [_slot(key=f"k_{i}") for i in range(4)]
        with pytest.raises(InvalidSlotError):
            SlotPolicy.validate(slots, max_slots=3)

    @pytest.mark.parametrize(
        "bad_key", ["Upper", "1starts_digit", "한글키", "has space", "", "a" * 51]
    )
    def test_invalid_key_pattern_rejected(self, bad_key):
        with pytest.raises(InvalidSlotError):
            SlotPolicy.validate([_slot(key=bad_key)])

    def test_duplicate_keys_rejected(self):
        with pytest.raises(InvalidSlotError):
            SlotPolicy.validate([_slot(), _slot()])

    def test_empty_label_rejected(self):
        with pytest.raises(InvalidSlotError):
            SlotPolicy.validate([_slot(label="")])

    def test_invalid_slot_type_rejected(self):
        with pytest.raises(InvalidSlotError):
            SlotPolicy.validate([_slot(slot_type="magic")])


class TestTemplateTokenPolicy:
    def test_valid_skeleton_passes(self):
        html = "<p>금액: {{loan_amount}}</p><p>소견: {{opinion}}</p>"
        slots = [_slot(), _slot(key="opinion", slot_type="generated")]
        TemplateTokenPolicy.validate(html, slots)

    def test_missing_slot_token_rejected(self):
        html = "<p>금액: {{loan_amount}}</p>"
        slots = [_slot(), _slot(key="opinion", slot_type="generated")]
        with pytest.raises(TemplateTokenMismatchError):
            TemplateTokenPolicy.validate(html, slots)

    def test_undefined_token_rejected(self):
        html = "<p>{{loan_amount}} {{ghost}}</p>"
        with pytest.raises(TemplateTokenMismatchError):
            TemplateTokenPolicy.validate(html, [_slot()])

    def test_empty_skeleton_rejected(self):
        with pytest.raises(TemplateTokenMismatchError):
            TemplateTokenPolicy.validate("   ", [_slot()])

    def test_same_token_multiple_occurrences_ok(self):
        html = "<p>{{loan_amount}} / 재확인 {{loan_amount}}</p>"
        TemplateTokenPolicy.validate(html, [_slot()])


class TestTemplateTokenPolicyHiddenBlock:
    """extractor-tokenize-style-skip §4 B-5·B-6: 숨은 요소 안 토큰은 저장 거부."""

    def test_token_only_in_style_rejected_with_hidden_reason(self):
        html = "<style>@page { size: 8.5in {{m}}in }</style><p>11월</p>"
        with pytest.raises(TemplateTokenMismatchError, match="서식"):
            TemplateTokenPolicy.validate(html, [_slot(key="m")])

    def test_token_in_style_and_body_rejected(self):
        html = "<style>a{width:{{m}}px}</style><p>{{m}}월</p>"
        with pytest.raises(TemplateTokenMismatchError, match="m"):
            TemplateTokenPolicy.validate(html, [_slot(key="m")])

    def test_token_in_script_rejected(self):
        html = "<script>var x = '{{m}}';</script><p>{{m}}</p>"
        with pytest.raises(TemplateTokenMismatchError):
            TemplateTokenPolicy.validate(html, [_slot(key="m")])

    def test_style_without_token_passes(self):
        html = "<style>@page { size: 8.5in 11in }</style><p>{{m}}월</p>"
        TemplateTokenPolicy.validate(html, [_slot(key="m")])


class TestHiddenBlockPolicy:
    """extractor-tokenize-style-skip §3.1 B-1~B-4."""

    def test_spans_cover_inner_content_of_each_hidden_tag(self):
        html = '<STYLE type="text/css">a{}</STYLE><p>x</p><script>s</script>'
        spans = HiddenBlockPolicy.spans(html)
        assert [html[a:b] for a, b in spans] == ["a{}", "s"]

    def test_noscript_and_template_are_hidden(self):
        html = "<noscript>n</noscript><template><style>t</style></template>"
        spans = HiddenBlockPolicy.spans(html)
        assert [html[a:b] for a, b in spans] == ["n", "<style>t</style>"]

    def test_unclosed_tag_is_not_hidden(self):
        assert HiddenBlockPolicy.spans("<style>a{} <p>{{m}}</p>") == []

    @pytest.mark.parametrize("html", [
        "<!-- <style> --><p>{{m}}월</p><style>a{}</style>",
        '<div title="<style>"></div><p>{{m}}월</p><style>a{}</style>',
        "<svg><script href='x'/></svg><p>{{m}}</p><script>s</script>",
    ])
    def test_g1_fake_open_tag_in_comment_or_attribute_ignored(self, html):
        """Act-1 G-1: 주석·속성값 안 <style 이나 자기닫힘 태그는 여는 태그가 아니다."""
        assert HiddenBlockPolicy.hidden_tokens(html) == []

    def test_g1_real_block_after_comment_still_hidden(self):
        html = "<!-- note --><style>a{width:{{m}}px}</style><p>x</p>"
        assert HiddenBlockPolicy.hidden_tokens(html) == ["m"]

    def test_g1_offsets_preserved_when_comment_masked(self):
        html = "<!-- <style> --><style>{{m}}</style><p>{{m}}</p>"
        restored, keys = HiddenBlockPolicy.restore_samples(
            html, [_slot(key="m", sample_value="11")]
        )
        assert restored == "<!-- <style> --><style>11</style><p>{{m}}</p>"
        assert keys == ["m"]

    @pytest.mark.parametrize("html", [
        "<style a" * 20000,           # '>' 없는 여는 태그 반복 (수정 전 31초)
        "<style>" * 20000,            # 닫는 태그 없는 블록 반복 (수정 전 79초)
        "<a " + 'x="y" ' * 5000,       # 닫히지 않은 태그 속성
    ], ids=["open-no-gt", "no-close-tag", "unclosed-attrs"])
    def test_g1_pathological_input_is_linear(self, html):
        """Act-1: 최대 skeleton(5MB) 저장·채움 경로가 멈추지 않도록 선형 시간 보장."""
        import time
        started = time.perf_counter()
        HiddenBlockPolicy.spans(html)
        assert time.perf_counter() - started < 2.0

    def test_hidden_tokens_in_order_without_duplicates(self):
        html = "<style>{{b}} {{a}} {{b}}</style><p>{{c}}</p>"
        assert HiddenBlockPolicy.hidden_tokens(html) == ["b", "a"]

    def test_restore_samples_only_inside_hidden_blocks(self):
        html = "<style>@page { size: 8.5in {{m}}in }</style><p>{{m}}월</p>"
        restored, keys = HiddenBlockPolicy.restore_samples(
            html, [_slot(key="m", sample_value="11")]
        )
        assert restored == "<style>@page { size: 8.5in 11in }</style><p>{{m}}월</p>"
        assert keys == ["m"]

    def test_restore_samples_keeps_unknown_key(self):
        html = "<style>{{ghost}}</style>"
        restored, keys = HiddenBlockPolicy.restore_samples(html, [_slot(key="m")])
        assert restored == html
        assert keys == []

    def test_restore_samples_no_hidden_block_is_identity(self):
        html = "<p>{{m}}</p>"
        assert HiddenBlockPolicy.restore_samples(html, [_slot(key="m")]) == (html, [])


class TestRegenPolicy:
    def test_within_limit_passes(self):
        RegenPolicy.validate(regen_count=0, max_regen=10)
        RegenPolicy.validate(regen_count=9, max_regen=10)

    def test_at_limit_rejected(self):
        with pytest.raises(RegenLimitExceededError):
            RegenPolicy.validate(regen_count=10, max_regen=10)

    def test_negative_count_rejected(self):
        with pytest.raises(RegenLimitExceededError):
            RegenPolicy.validate(regen_count=-1, max_regen=10)


class TestUnfilledSlotPolicy:
    """GB6: 미근거 = 공란 판정 + 하이라이트 마크업."""

    @pytest.mark.parametrize("value", [None, "", "   "])
    def test_unfilled_values(self, value):
        assert UnfilledSlotPolicy.is_unfilled(value) is True

    def test_filled_value(self):
        assert UnfilledSlotPolicy.is_unfilled("5억 원") is False

    def test_render_unfilled_contains_key_but_not_label(self):
        """라벨은 병기하지 않는다 (2026-11-06): 양식의 라벨과 중복되고
        년/월/일처럼 한 줄에 여러 슬롯이 있으면 표식이 어색해진다."""
        markup = UnfilledSlotPolicy.render_unfilled(_slot())
        assert 'data-unfilled="loan_amount"' in markup
        assert "여신금액" not in markup
        assert markup.startswith("<mark")
        assert markup.endswith(f"{UnfilledSlotPolicy.UNFILLED_MARKER}</mark>")

    def test_render_unfilled_contains_text_marker(self):
        """D8: html→docx 변환(htmldocx)이 mark 스타일을 소실해도
        텍스트 표식 [미기재]는 산출물에 생존해야 한다 (PoC 실측)."""
        markup = UnfilledSlotPolicy.render_unfilled(_slot())
        assert "[미기재]" in markup


class TestSlotGroupPolicy:
    """같은 라벨 묶음(년/월/일)은 전부 채우거나 전부 공란 (규칙 7 결정적 후처리)."""

    _DATE = [
        _slot("d_year", "심의일자"),
        _slot("d_month", "심의일자"),
        _slot("d_day", "심의일자"),
        _slot("company", "업체명"),
    ]

    def test_partial_group_is_blanked_entirely(self):
        values = {"d_year": None, "d_month": "11", "d_day": "", "company": "한빛상사"}
        out = SlotGroupPolicy.blank_partial_groups(self._DATE, values)
        assert out["d_year"] is None and out["d_month"] is None and out["d_day"] is None
        assert out["company"] == "한빛상사"  # 단일 슬롯은 영향 없음

    def test_fully_filled_group_is_kept(self):
        values = {"d_year": "2026", "d_month": "11", "d_day": "06", "company": None}
        out = SlotGroupPolicy.blank_partial_groups(self._DATE, values)
        assert (out["d_year"], out["d_month"], out["d_day"]) == ("2026", "11", "06")
        assert out["company"] is None

    def test_does_not_mutate_input(self):
        values = {"d_year": None, "d_month": "11", "d_day": "06", "company": "x"}
        SlotGroupPolicy.blank_partial_groups(self._DATE, values)
        assert values["d_month"] == "11"


class TestSlotValuePolicy:
    def test_strips_token_braces(self):
        assert "{{" not in SlotValuePolicy.sanitize("악의적 {{ghost}} 값")
        assert "}}" not in SlotValuePolicy.sanitize("악의적 {{ghost}} 값")

    def test_normal_value_unchanged(self):
        assert SlotValuePolicy.sanitize("500,000,000원") == "500,000,000원"


class TestHtmlSanitizePolicy:
    def test_removes_script_tags(self):
        html = "<p>ok</p><script>alert(1)</script>"
        cleaned = HtmlSanitizePolicy.clean(html)
        assert "<script" not in cleaned.lower()
        assert "<p>ok</p>" in cleaned

    def test_removes_event_handler_attributes(self):
        html = '<img src="x" onerror="alert(1)"><div onclick="x()">t</div>'
        cleaned = HtmlSanitizePolicy.clean(html)
        assert "onerror" not in cleaned.lower()
        assert "onclick" not in cleaned.lower()

    def test_removes_iframe(self):
        cleaned = HtmlSanitizePolicy.clean('<iframe src="evil"></iframe><b>k</b>')
        assert "<iframe" not in cleaned.lower()
        assert "<b>k</b>" in cleaned

    def test_removes_javascript_url(self):
        cleaned = HtmlSanitizePolicy.clean('<a href="javascript:bad()">x</a>')
        assert "javascript:" not in cleaned.lower()
