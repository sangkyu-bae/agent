"""Document Theme Router: 문서 테마 CRUD API (document-theme Design §4).

/api/v1/document-themes — 목록은 GET + 쿼리(D16, skills/list=POST 혼동 회피).
POST /preview는 /{theme_id} 경로와 메서드가 겹치지 않아 선언 순서 영향이 없다.

오류 매핑 (Design §6.1):
- DocumentThemeNotFoundError → 404 (열람 권한 없음도 존재 비노출)
- PermissionError → 403
- ValueError(InvalidThemeSpecError·InvalidThemeLogoError 포함) → 422
- 미리보기: McpToolNotConfiguredError → 503, McpConversionError → 502
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from src.application.document_theme.schemas import (
    CreateDocumentThemeRequest,
    DocumentThemeDetail,
    ListDocumentThemesResponse,
    UpdateDocumentThemeRequest,
)
from src.domain.auth.entities import User
from src.domain.document_extractor.exceptions import (
    McpConversionError,
    McpToolNotConfiguredError,
)
from src.domain.document_theme.exceptions import DocumentThemeNotFoundError
from src.interfaces.dependencies.auth import get_current_user

router = APIRouter(prefix="/api/v1/document-themes", tags=["Document Theme"])


# ── DI 플레이스홀더 (main.py에서 override) ──────────────────────────────

def get_create_document_theme_use_case():
    raise NotImplementedError


def get_get_document_theme_use_case():
    raise NotImplementedError


def get_list_document_themes_use_case():
    raise NotImplementedError


def get_update_document_theme_use_case():
    raise NotImplementedError


def get_delete_document_theme_use_case():
    raise NotImplementedError


def get_preview_document_theme_use_case():
    raise NotImplementedError


class PreviewDocumentThemeRequest(BaseModel):
    spec: dict = Field(default_factory=dict)
    logo_data_url: str | None = None


def _viewer(user: User) -> tuple[str, str]:
    return str(user.id), user.role.value


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="문서 테마를 찾을 수 없습니다.")


# ── 엔드포인트 ─────────────────────────────────────────────────────────────

@router.post("", response_model=DocumentThemeDetail, status_code=201)
async def create_document_theme(
    body: CreateDocumentThemeRequest,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_create_document_theme_use_case),
):
    request_id = str(uuid.uuid4())
    try:
        return await use_case.execute(body, str(current_user.id), request_id)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post(
    "/preview",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def preview_document_theme(
    body: PreviewDocumentThemeRequest,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_preview_document_theme_use_case),
):
    """저장 전 테마 값으로 견본 PDF를 만든다 (저장하지 않음)."""
    request_id = str(uuid.uuid4())
    try:
        pdf = await use_case.execute(body.spec, body.logo_data_url, request_id)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except McpToolNotConfiguredError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except McpConversionError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="theme-preview.pdf"'},
    )


@router.get("", response_model=ListDocumentThemesResponse)
async def list_document_themes(
    scope: str = Query("mine", description="mine | accessible"),
    search: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_list_document_themes_use_case),
):
    request_id = str(uuid.uuid4())
    user_id, role = _viewer(current_user)
    try:
        return await use_case.execute(user_id, role, scope, search, page, size, request_id)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.get("/{theme_id}", response_model=DocumentThemeDetail)
async def get_document_theme(
    theme_id: str,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_get_document_theme_use_case),
):
    request_id = str(uuid.uuid4())
    user_id, role = _viewer(current_user)
    try:
        return await use_case.execute(theme_id, user_id, role, request_id)
    except DocumentThemeNotFoundError:
        raise _not_found()


@router.put("/{theme_id}", response_model=DocumentThemeDetail)
async def update_document_theme(
    theme_id: str,
    body: UpdateDocumentThemeRequest,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_update_document_theme_use_case),
):
    request_id = str(uuid.uuid4())
    user_id, role = _viewer(current_user)
    try:
        return await use_case.execute(theme_id, body, user_id, role, request_id)
    except DocumentThemeNotFoundError:
        raise _not_found()
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e) or "수정 권한이 없습니다.")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.delete("/{theme_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document_theme(
    theme_id: str,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_delete_document_theme_use_case),
):
    request_id = str(uuid.uuid4())
    user_id, role = _viewer(current_user)
    try:
        await use_case.execute(theme_id, user_id, role, request_id)
    except DocumentThemeNotFoundError:
        raise _not_found()
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e) or "삭제 권한이 없습니다.")
