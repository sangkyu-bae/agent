"""document_theme 포트 (Design §9.1).

- DocumentThemeRepositoryInterface: CRUD 저장소 (요청 세션)
- DocumentThemeReaderInterface: 실행 시점 읽기 전용 조회 (요청 세션 밖, 생성 노드용)
- ThemeApplierInterface + PreparedDocument: 테마 → 변환 입력 준비
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass

from src.domain.document_theme.schemas import DocumentTheme


@dataclass(frozen=True)
class PreparedDocument:
    """변환 어댑터에 넘길 입력 (Design §2.2).

    - html: PDF는 테마 CSS가 들어간 HTML, Word는 원본 HTML
    - options: MCP 변환 옵션 (Word: base_docx·table_style), 없으면 None
    - embed_font: idt 폰트 임베드 여부 (D14 — 테마 글꼴이 임베드 대상이 아니면 False)
    - font_extra_text: <style> 안에만 있는 머리글·바닥글 문자 (서브셋에 포함)
    """

    html: str
    options: dict | None
    embed_font: bool
    font_extra_text: str

    @classmethod
    def plain(cls, html: str) -> "PreparedDocument":
        """테마 없음 — 기존 변환과 같은 입력."""
        return cls(html=html, options=None, embed_font=True, font_extra_text="")

    @property
    def is_plain(self) -> bool:
        return self.options is None and self.embed_font and not self.font_extra_text


class ThemeApplierInterface(ABC):
    @abstractmethod
    def prepare(
        self,
        html: str,
        output_format: str,
        theme: DocumentTheme | None,
        request_id: str,
    ) -> PreparedDocument:
        """테마를 입힐 변환 입력을 만든다. 실패하면 plain으로 폴백(fail-open, D7)."""


class DocumentThemeReaderInterface(ABC):
    @abstractmethod
    async def find_by_id(self, theme_id: str, request_id: str) -> DocumentTheme | None:
        """PK 단건 조회 (삭제 포함, 로고 포함). 판정(active 여부)은 호출자 몫."""


class DocumentThemeRepositoryInterface(ABC):

    @abstractmethod
    async def save(self, theme: DocumentTheme, request_id: str) -> DocumentTheme:
        """INSERT."""

    @abstractmethod
    async def find_by_id(self, theme_id: str, request_id: str) -> DocumentTheme | None:
        """PK 단건 조회 (삭제 포함, 로고 포함)."""

    @abstractmethod
    async def update(self, theme: DocumentTheme, request_id: str) -> DocumentTheme:
        """UPDATE (로고 포함 전체 필드)."""

    @abstractmethod
    async def list_accessible(
        self,
        viewer_user_id: str,
        viewer_department_ids: list[str],
        scope: str,
        search: str | None,
        page: int,
        size: int,
        request_id: str,
    ) -> tuple[list[DocumentTheme], int]:
        """scope: mine(내 테마) | accessible(열람 가능 전체). active만, 최신순.

        목록은 로고 바이트를 읽지 않는다(logo=None, logo_mime은 채움 → has_logo).
        """

    @abstractmethod
    async def soft_delete(self, theme_id: str, request_id: str) -> None:
        """status='deleted'."""

    @abstractmethod
    async def count_usage(self, theme_id: str, request_id: str) -> int:
        """이 테마를 참조하는 active 문서 유형 수."""

    @abstractmethod
    async def count_usage_bulk(
        self, theme_ids: list[str], request_id: str
    ) -> dict[str, int]:
        """여러 테마의 사용 수. 참조가 없으면 0."""
