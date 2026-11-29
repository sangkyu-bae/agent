"""Domain 테스트: ThemeCssPolicy (Design §2.2·§7, 테스트 #3~#6)."""
import dataclasses
import re

import pytest

from src.domain.document_theme.css_policy import ThemeCssPolicy
from src.domain.document_theme.schemas import ThemeSpec

LOGO = "data:image/png;base64,iVBORw0KGgo="


def _spec(**overrides) -> ThemeSpec:
    return dataclasses.replace(ThemeSpec.default(), **overrides)


def _style_body(css: str) -> str:
    match = re.search(r"<style[^>]*>(.*)</style>", css, re.S)
    assert match, css
    return match.group(1)


class TestBuildCss:
    def test_deterministic(self):
        a = ThemeCssPolicy.build_style(ThemeSpec.default(), LOGO)
        b = ThemeCssPolicy.build_style(ThemeSpec.default(), LOGO)
        assert a == b

    def test_contains_theme_values(self):
        css = ThemeCssPolicy.build_style(ThemeSpec.default(), LOGO)
        assert "size: A4 portrait" in css
        assert "margin: 25mm 20mm 25mm 20mm" in css
        assert "font-family: 'Pretendard'" in css
        assert "font-size: 10.5pt" in css
        assert "line-height: 1.6" in css
        assert "h1 { font-size: 20pt; color: #1F3864; font-weight: 700; }" in css
        assert "strong { color: #C00000; }" in css
        assert "background: #D9E2F3" in css
        assert "counter(page)" in css and "counter(pages)" in css
        assert LOGO in css

    def test_noto_font_uses_system_family(self):
        css = ThemeCssPolicy.build_style(_spec(font="noto_sans_kr"), None)
        assert "font-family: 'Noto Sans CJK KR'" in css

    def test_heading_not_bold(self):
        css = ThemeCssPolicy.build_style(
            _spec(h2=dataclasses.replace(ThemeSpec.default().h2, bold=False)), None
        )
        assert "h2 { font-size: 14pt; color: #1F3864; font-weight: 400; }" in css

    def test_letter_landscape(self):
        css = ThemeCssPolicy.build_style(_spec(page_size="LETTER", orientation="landscape"), None)
        assert "size: letter landscape" in css

    def test_logo_left_puts_text_right(self):
        css = ThemeCssPolicy.build_style(_spec(header_text="대외비"), LOGO)
        assert re.search(r"@top-left \{ content: url\(", css)
        assert re.search(r'@top-right \{ content: "대외비"', css)

    def test_logo_right_puts_text_left(self):
        css = ThemeCssPolicy.build_style(_spec(header_text="대외비", logo_position="right"), LOGO)
        assert re.search(r"@top-right \{ content: url\(", css)
        assert re.search(r'@top-left \{ content: "대외비"', css)

    def test_no_logo_when_position_none_or_missing(self):
        assert "url(" not in ThemeCssPolicy.build_style(_spec(logo_position="none"), LOGO)
        assert "url(" not in ThemeCssPolicy.build_style(ThemeSpec.default(), None)

    def test_empty_texts_and_no_page_number_omit_boxes(self):
        css = ThemeCssPolicy.build_style(
            _spec(header_text="", footer_text="", page_number=False, logo_position="none"),
            None,
        )
        assert "@top-" not in css
        assert "@bottom-" not in css

    def test_footer_and_page_number_boxes(self):
        css = ThemeCssPolicy.build_style(_spec(footer_text="상상인"), None)
        assert re.search(r'@bottom-left \{ content: "상상인"', css)
        assert "@bottom-right { content: counter(page)" in css


class TestEscape:
    @pytest.mark.parametrize(
        "text",
        [
            '"; } body { display: none } /*',
            "</style><script>alert(1)</script>",
            "back\\slash",
            "따옴표 '작은' \"큰\"",
        ],
    )
    def test_user_text_cannot_escape_string(self, text):
        style = ThemeCssPolicy.build_style(_spec(header_text=text), None)
        body = _style_body(style)
        assert "<" not in body and ">" not in body
        assert "</style" not in body.lower()
        # content 문자열 안에서 이스케이프되지 않은 큰따옴표가 없어야 한다
        content = re.search(r'@top-right \{ content: "((?:[^"\\]|\\.)*)"', body)
        assert content is not None
        assert "display: none" not in body.split("content:")[0]

    def test_escape_rules(self):
        assert ThemeCssPolicy.escape_css_string('a"b') == "a\\22 b"
        assert ThemeCssPolicy.escape_css_string("a\\b") == "a\\5C b"
        assert ThemeCssPolicy.escape_css_string("<>") == "\\3C \\3E "
        assert ThemeCssPolicy.escape_css_string("한글 OK") == "한글 OK"


class TestInject:
    STYLE = "<style>x{}</style>"

    def test_inject_into_head(self):
        out = ThemeCssPolicy.inject("<html><head><title>t</title></head><body>b</body></html>", self.STYLE)
        assert out == "<html><head><title>t</title>" + self.STYLE + "</head><body>b</body></html>"

    def test_inject_after_html_open(self):
        out = ThemeCssPolicy.inject("<html><body>b</body></html>", self.STYLE)
        assert out.startswith('<html><head><meta charset="utf-8">' + self.STYLE + "</head>")

    def test_inject_wraps_fragment(self):
        out = ThemeCssPolicy.inject("<h1>제목</h1>", self.STYLE)
        assert out == (
            '<html><head><meta charset="utf-8">' + self.STYLE
            + "</head><body><h1>제목</h1></body></html>"
        )

    def test_extra_text_for_font_subset(self):
        spec = _spec(header_text="대외비", footer_text="상상인", page_number=False)
        assert ThemeCssPolicy.margin_texts(spec) == "대외비 상상인"

    def test_extra_text_includes_page_number_glyphs(self):
        """실렌더에서 쪽 번호 '/'가 대체 글꼴로 빠졌던 문제 재발 방지."""
        spec = _spec(header_text="대외비", footer_text="", page_number=True)
        assert ThemeCssPolicy.margin_texts(spec) == "대외비 0123456789/"
