"""agent_folder 엔티티 — Design §3.1."""

from dataclasses import dataclass
from datetime import datetime


@dataclass
class AgentFolder:
    id: str
    user_id: str
    name: str
    sort_order: int
    created_at: datetime
    updated_at: datetime


@dataclass
class LibraryAgent:
    """사이드바 요약 조회 한 줄 — reader가 source_type까지 계산해 넘긴다 (Design §9.2).

    agent_builder 도메인에 의존하지 않도록 필요한 요약 컬럼만 담는다.
    """

    agent_id: str
    name: str
    description: str
    source_type: str  # owned | forked | subscribed
    visibility: str
    temperature: float
    owner_user_id: str
    forked_from: str | None
    llm_model_id: str | None
    created_at: datetime
