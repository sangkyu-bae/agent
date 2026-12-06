"""document_generator 라우터 (builder-doc-type-guard Design §4.1).

- POST /api/v1/document-generator/outline-draft : 요청 문장 → 문서 유형 초안 (무저장)

저장은 기존 POST/PATCH /api/v1/agents 의 document_generation_type 을 쓴다.
DI placeholder 는 main.py 에서 override 한다.
"""
import uuid

from fastapi import APIRouter, Depends

from src.application.document_generator.outline_draft_use_case import (
    DraftGenerationOutlineUseCase,
)
from src.application.document_generator.schemas import (
    OutlineDraftRequest,
    OutlineDraftResponse,
)
from src.domain.auth.entities import User
from src.interfaces.dependencies.auth import get_current_user

router = APIRouter(
    prefix="/api/v1/document-generator", tags=["document-generator"]
)


def get_draft_generation_outline_use_case() -> DraftGenerationOutlineUseCase:
    raise NotImplementedError("DraftGenerationOutlineUseCase not initialized")


@router.post("/outline-draft", response_model=OutlineDraftResponse)
async def draft_outline(
    body: OutlineDraftRequest,
    current_user: User = Depends(get_current_user),
    use_case: DraftGenerationOutlineUseCase = Depends(
        get_draft_generation_outline_use_case
    ),
) -> OutlineDraftResponse:
    """LLM 실패도 200 + degraded=true 로 돌려준다 (Plan FR-04)."""
    return await use_case.execute(body, str(uuid.uuid4()))
