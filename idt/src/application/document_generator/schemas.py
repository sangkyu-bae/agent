"""문서 유형 초안 요청/응답 (builder-doc-type-guard Design §4.2)."""
from pydantic import BaseModel, Field


class OutlineDraftRequest(BaseModel):
    user_request: str = Field(..., min_length=1, max_length=1000)
    purpose: str = Field("", max_length=300)  # 위저드 의도 슬롯 (선택)
    agent_name: str = Field("", max_length=200)


class OutlineSectionDto(BaseModel):
    title: str
    guidance: str = ""


class OutlineDraftResponse(BaseModel):
    """무저장 초안. LLM 실패·0섹션이면 degraded=True + sections=[] (항상 200)."""

    name: str = ""
    description: str = ""
    sections: list[OutlineSectionDto] = Field(default_factory=list)
    output_format: str = "docx"
    degraded: bool = False
