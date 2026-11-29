"""PreviewDocumentThemeUseCase: 저장 전 값으로 견본 PDF 생성 (Design §4.2 preview, FR-10).

고정 견본 HTML(PREVIEW_HTML)에 테마를 입혀 PDF로 변환한다. 저장하지 않는다.
변환 도구는 문서생성기와 같은 폴백 체인(generator 설정 → extractor 설정)을 쓴다.
"""
from datetime import datetime, timezone

from src.domain.document_extractor.exceptions import McpToolNotConfiguredError
from src.domain.document_theme.interfaces import ThemeApplierInterface
from src.domain.document_theme.policies import ThemeLogoPolicy, ThemeSpecPolicy
from src.domain.document_theme.preview_sample import PREVIEW_HTML
from src.domain.document_theme.schemas import (
    THEME_STATUS_ACTIVE,
    DocumentTheme,
    ThemeSpec,
    ThemeVisibility,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface

_PREVIEW_FORMAT = "pdf"


class PreviewDocumentThemeUseCase:
    def __init__(
        self,
        theme_applier: ThemeApplierInterface,
        conversion_adapter,
        logger: LoggerInterface,
        default_html_to_doc_tool_id: str = "",
        fallback_html_to_doc_tool_id: str = "",
        logo_max_kb: int = 200,
    ) -> None:
        self._applier = theme_applier
        self._adapter = conversion_adapter
        self._logger = logger
        self._default_h2d = default_html_to_doc_tool_id
        self._fallback_h2d = fallback_html_to_doc_tool_id
        self._logo_max_kb = logo_max_kb

    async def execute(
        self, spec: dict, logo_data_url: str | None, request_id: str
    ) -> bytes:
        cleaned = ThemeSpecPolicy.clean(ThemeSpec.from_dict(spec))
        logo, mime = (
            ThemeLogoPolicy.parse_data_url(logo_data_url, self._logo_max_kb)
            if logo_data_url
            else (None, None)
        )
        tool_id = self._default_h2d or self._fallback_h2d
        if not tool_id:
            raise McpToolNotConfiguredError(
                "html→pdf 변환 MCP 도구가 지정되지 않았습니다. "
                "DOCUMENT_GENERATOR_HTML_TO_DOC_TOOL_ID 설정을 등록하세요."
            )

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        draft = DocumentTheme(
            id="preview", user_id="", name="preview", description="", spec=cleaned,
            logo=logo, logo_mime=mime, visibility=ThemeVisibility.PRIVATE,
            department_id=None, status=THEME_STATUS_ACTIVE, created_at=now, updated_at=now,
        )
        prepared = self._applier.prepare(PREVIEW_HTML, _PREVIEW_FORMAT, draft, request_id)
        pdf = await self._adapter.to_document(
            prepared.html, _PREVIEW_FORMAT, tool_id, request_id,
            options=prepared.options,
            embed_font=prepared.embed_font,
            font_extra_text=prepared.font_extra_text,
        )
        self._logger.info(
            "PreviewDocumentThemeUseCase done", request_id=request_id, bytes=len(pdf)
        )
        return pdf
