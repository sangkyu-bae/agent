"""ThemeCssPolicy: 테마 → PDF용 CSS (Design §2.2·§7, D5).

순수 문자열 생성 — I/O 없음. 같은 입력이면 같은 문자열(결정적).
사용자 문자열은 머리글·바닥글 문구뿐이며 escape_css_string()을 거친다.
색·글꼴·숫자는 ThemeSpecPolicy로 검증된 값만 들어온다는 전제다.
WeasyPrint `@page` margin box로 머리글·바닥글·쪽 번호·로고를 그린다(스파이크 §1.4).
"""
import re

from src.domain.document_theme.fonts import THEME_FONTS
from src.domain.document_theme.schemas import HeadingSpec, ThemeSpec

_FALLBACK_STACK = "'Noto Sans CJK KR', sans-serif"
_MARGIN_TEXT_STYLE = "font-size: 8pt; color: #666666; vertical-align: bottom;"
_HEAD_CLOSE_RE = re.compile(r"</head\s*>", re.IGNORECASE)
_HTML_OPEN_RE = re.compile(r"<html\b[^>]*>", re.IGNORECASE)
_PAGE_NUMBER_CHARS = "0123456789/"
_ESCAPE_CHARS = {'"': "\\22 ", "\\": "\\5C ", "<": "\\3C ", ">": "\\3E ", "'": "\\27 "}


def _num(value: float) -> str:
    return f"{value:g}"


class ThemeCssPolicy:
    @staticmethod
    def escape_css_string(text: str) -> str:
        """CSS 큰따옴표 문자열 안에 넣을 수 있게 이스케이프. 제어 문자는 제거."""
        out = []
        for ch in text:
            if ch in _ESCAPE_CHARS:
                out.append(_ESCAPE_CHARS[ch])
            elif ord(ch) < 0x20 or ord(ch) == 0x7F:
                continue
            else:
                out.append(ch)
        return "".join(out)

    @staticmethod
    def margin_texts(spec: ThemeSpec) -> str:
        """폰트 서브셋에 더할 문자 — <style> 안 문자는 서브셋에서 빠진다(D14).

        머리글·바닥글 문구와, 쪽 번호를 켜면 "1 / 3"을 그릴 숫자와 '/'를 더한다
        (실렌더 확인: 빠지면 '/'가 대체 글꼴로 그려짐).
        """
        parts = [t for t in (spec.header_text, spec.footer_text) if t]
        if spec.page_number:
            parts.append(_PAGE_NUMBER_CHARS)
        return " ".join(parts)

    @classmethod
    def build_style(cls, spec: ThemeSpec, logo_data_url: str | None) -> str:
        """<style> 블록 하나를 반환한다."""
        family = THEME_FONTS[spec.font].pdf_family
        font_stack = (
            _FALLBACK_STACK if _FALLBACK_STACK.startswith(f"'{family}'")
            else f"'{family}', {_FALLBACK_STACK}"
        )
        rules = [
            cls._page_rule(spec, logo_data_url, font_stack),
            f"html {{ font-family: {font_stack}; font-size: {_num(spec.body_size_pt)}pt; "
            f"line-height: {_num(spec.line_height)}; }}",
            cls._heading_rule("h1", spec.h1, spec.color_heading),
            cls._heading_rule("h2", spec.h2, spec.color_heading),
            cls._heading_rule("h3", spec.h3, spec.color_heading),
            f"strong {{ color: {spec.color_accent}; }}",
            "table { border-collapse: collapse; width: 100%; }",
            "th, td { border: 0.5pt solid #999999; padding: 3pt 5pt; }",
            f"thead th {{ background: {spec.table_header_bg}; "
            f"color: {spec.table_header_fg}; }}",
        ]
        return "<style>\n" + "\n".join(rules) + "\n</style>"

    @staticmethod
    def inject(html: str, style: str) -> str:
        """HtmlFontEmbedder._inject와 같은 3분기: </head> 앞 / <html> 뒤 / 조각 감싸기."""
        if _HEAD_CLOSE_RE.search(html):
            return _HEAD_CLOSE_RE.sub(lambda m: style + m.group(0), html, count=1)
        html_open = _HTML_OPEN_RE.search(html)
        if html_open:
            head = f'<head><meta charset="utf-8">{style}</head>'
            return html[: html_open.end()] + head + html[html_open.end():]
        return f'<html><head><meta charset="utf-8">{style}</head><body>{html}</body></html>'

    # ── 내부 ────────────────────────────────────────────────────────────
    @staticmethod
    def _heading_rule(tag: str, heading: HeadingSpec, color: str) -> str:
        weight = 700 if heading.bold else 400
        return (
            f"{tag} {{ font-size: {_num(heading.size_pt)}pt; color: {color}; "
            f"font-weight: {weight}; }}"
        )

    @classmethod
    def _page_rule(cls, spec: ThemeSpec, logo_data_url: str | None, font_stack: str) -> str:
        m = spec.margin_mm
        lines = [
            "@page {",
            f"  size: {spec.page_size.lower() if spec.page_size == 'LETTER' else spec.page_size}"
            f" {spec.orientation};",
            f"  margin: {_num(m.top)}mm {_num(m.right)}mm {_num(m.bottom)}mm {_num(m.left)}mm;",
        ]
        has_logo = bool(logo_data_url) and spec.logo_position != "none"
        text_box = "@top-left" if spec.logo_position == "right" else "@top-right"
        if has_logo:
            logo_box = "@top-right" if spec.logo_position == "right" else "@top-left"
            lines.append(
                f"  {logo_box} {{ content: url({logo_data_url}); width: 40mm; "
                "vertical-align: bottom; }"
            )
        if spec.header_text:
            lines.append(cls._text_box(text_box, spec.header_text, font_stack))
        if spec.footer_text:
            lines.append(cls._text_box("@bottom-left", spec.footer_text, font_stack))
        if spec.page_number:
            lines.append(
                '  @bottom-right { content: counter(page) " / " counter(pages); '
                f"font-family: {font_stack}; {_MARGIN_TEXT_STYLE} }}"
            )
        lines.append("}")
        return "\n".join(lines)

    @classmethod
    def _text_box(cls, box: str, text: str, font_stack: str) -> str:
        return (
            f'  {box} {{ content: "{cls.escape_css_string(text)}"; '
            f"font-family: {font_stack}; {_MARGIN_TEXT_STYLE} }}"
        )
