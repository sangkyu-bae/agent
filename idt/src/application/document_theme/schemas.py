"""document_theme 요청/응답 DTO + 엔티티 → 응답 매핑 (Design §4.2).

spec은 API에서 dict로 주고받는다(키는 ThemeSpec 필드와 동일한 snake_case).
로고는 data URL 문자열로 주고받는다(D8). 수정 요청의 logo_data_url은
키 없음(유지) / null(삭제) / 값(교체) 세 상태를 model_fields_set으로 구분한다.
"""
from pydantic import BaseModel, Field

from src.domain.document_theme.policies import (
    ThemeAccessInput,
    ThemeLogoPolicy,
    ThemeVisibilityPolicy,
)
from src.domain.document_theme.schemas import DocumentTheme

THEME_LIST_SCOPES = ("mine", "accessible")


class CreateDocumentThemeRequest(BaseModel):
    # G-10: ThemeMetaPolicy.MAX_NAME_LENGTH(100)과 같은 상한
    name: str = Field(..., max_length=100)
    description: str = ""
    spec: dict = Field(default_factory=dict)
    logo_data_url: str | None = None
    visibility: str = "private"
    department_id: str | None = None


class UpdateDocumentThemeRequest(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    description: str | None = None
    spec: dict | None = None
    logo_data_url: str | None = None
    visibility: str | None = None
    department_id: str | None = None

    @property
    def logo_specified(self) -> bool:
        return "logo_data_url" in self.model_fields_set


class DocumentThemeDetail(BaseModel):
    id: str
    name: str
    description: str
    spec: dict
    logo_data_url: str | None
    visibility: str
    department_id: str | None
    owner_user_id: str
    can_edit: bool
    can_delete: bool
    usage_count: int
    created_at: str
    updated_at: str


class DocumentThemeSummary(BaseModel):
    id: str
    name: str
    description: str
    visibility: str
    department_id: str | None
    owner_user_id: str
    has_logo: bool
    usage_count: int
    can_edit: bool
    can_delete: bool
    updated_at: str


class ListDocumentThemesResponse(BaseModel):
    themes: list[DocumentThemeSummary]
    total: int
    page: int
    size: int


def access_input(
    theme: DocumentTheme,
    viewer_user_id: str,
    viewer_role: str,
    viewer_department_ids: list[str],
) -> ThemeAccessInput:
    return ThemeAccessInput(
        owner_id=theme.user_id,
        visibility=theme.visibility.value,
        department_id=theme.department_id,
        viewer_user_id=viewer_user_id,
        viewer_department_ids=list(viewer_department_ids),
        viewer_role=viewer_role,
    )


def to_detail(theme: DocumentTheme, ctx: ThemeAccessInput, usage_count: int) -> DocumentThemeDetail:
    logo_url = (
        ThemeLogoPolicy.to_data_url(theme.logo, theme.logo_mime)
        if theme.logo is not None and theme.logo_mime
        else None
    )
    return DocumentThemeDetail(
        id=theme.id,
        name=theme.name,
        description=theme.description,
        spec=theme.spec.to_dict(),
        logo_data_url=logo_url,
        visibility=theme.visibility.value,
        department_id=theme.department_id,
        owner_user_id=theme.user_id,
        can_edit=ThemeVisibilityPolicy.can_edit(ctx),
        can_delete=ThemeVisibilityPolicy.can_delete(ctx),
        usage_count=usage_count,
        created_at=theme.created_at.isoformat(),
        updated_at=theme.updated_at.isoformat(),
    )


def to_summary(theme: DocumentTheme, ctx: ThemeAccessInput, usage_count: int) -> DocumentThemeSummary:
    return DocumentThemeSummary(
        id=theme.id,
        name=theme.name,
        description=theme.description,
        visibility=theme.visibility.value,
        department_id=theme.department_id,
        owner_user_id=theme.user_id,
        has_logo=theme.has_logo,
        usage_count=usage_count,
        can_edit=ThemeVisibilityPolicy.can_edit(ctx),
        can_delete=ThemeVisibilityPolicy.can_delete(ctx),
        updated_at=theme.updated_at.isoformat(),
    )
