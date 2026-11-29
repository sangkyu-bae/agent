"""ThemeApplier: 테마 → 변환 입력 준비 (Design §2.2·D5·D14·D7).

- PDF : ThemeCssPolicy로 <style> 주입. 테마 글꼴이 임베드 대상이 아니면 폰트 임베드를 끈다
        (임베더가 h1~td에 Pretendard를 강제해 다른 글꼴을 덮어쓰기 때문). 머리글·바닥글 문자는
        <style> 안에 있어 서브셋에서 빠지므로 font_extra_text로 따로 넘긴다.
- Word: DocxThemeBuilder로 기준 docx를 만들어 options(base_docx·table_style)로 넘긴다.
        HTML은 그대로 — 모양은 기준 문서 스타일이 정한다.
테마가 없거나 준비 중 예외가 나면 plain(기존 변환과 같은 입력)으로 폴백한다(fail-open).
"""
import base64

from src.domain.document_theme.css_policy import ThemeCssPolicy
from src.domain.document_theme.fonts import THEME_FONTS
from src.domain.document_theme.interfaces import PreparedDocument, ThemeApplierInterface
from src.domain.document_theme.policies import ThemeLogoPolicy
from src.domain.document_theme.schemas import DocumentTheme
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.infrastructure.document_theme.docx_theme_builder import (
    THEME_TABLE_STYLE,
    DocxThemeBuilder,
)


class ThemeApplier(ThemeApplierInterface):
    def __init__(self, docx_builder: DocxThemeBuilder, logger: LoggerInterface) -> None:
        self._docx_builder = docx_builder
        self._logger = logger

    def prepare(
        self,
        html: str,
        output_format: str,
        theme: DocumentTheme | None,
        request_id: str,
    ) -> PreparedDocument:
        if theme is None:
            return PreparedDocument.plain(html)
        try:
            fmt = output_format.lower()
            if fmt == "pdf":
                prepared = self._for_pdf(html, theme)
            elif fmt == "docx":
                prepared = self._for_docx(html, theme)
            else:
                return PreparedDocument.plain(html)
        except Exception as e:  # fail-open (D7): 테마 없이 생성
            self._logger.warning(
                "document theme apply failed, fallback to plain",
                request_id=request_id,
                theme_id=theme.id,
                output_format=output_format,
                reason=str(e),
            )
            return PreparedDocument.plain(html)
        self._logger.info(
            "document theme applied",
            request_id=request_id,
            theme_id=theme.id,
            output_format=output_format,
        )
        return prepared

    @staticmethod
    def _for_pdf(html: str, theme: DocumentTheme) -> PreparedDocument:
        spec = theme.spec
        logo_url = (
            ThemeLogoPolicy.to_data_url(theme.logo, theme.logo_mime)
            if theme.logo is not None and theme.logo_mime
            else None
        )
        style = ThemeCssPolicy.build_style(spec, logo_url)
        return PreparedDocument(
            html=ThemeCssPolicy.inject(html, style),
            options=None,
            embed_font=THEME_FONTS[spec.font].embed,
            font_extra_text=ThemeCssPolicy.margin_texts(spec),
        )

    def _for_docx(self, html: str, theme: DocumentTheme) -> PreparedDocument:
        base = self._docx_builder.build(theme.spec, theme.logo, theme.logo_mime)
        return PreparedDocument(
            html=html,
            options={
                "base_docx": base64.b64encode(base).decode("ascii"),
                "table_style": THEME_TABLE_STYLE,
            },
            embed_font=True,
            font_extra_text="",
        )
