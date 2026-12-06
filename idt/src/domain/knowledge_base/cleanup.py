"""KB 삭제 정리 결과·판정 (kb-delete-cleanup Design §3.1).

KB 를 지울 때 소속 문서를 모두 지우고, 자동 생성 컬렉션은 다른 active KB 가
쓰지 않을 때만 통째로 지운다. 사용자가 고른 공유 컬렉션은 절대 지우지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.knowledge_base.quick_setup_policy import KbQuickSetupPolicy

REASON_BUSY = "busy"  # 섹션 요약 진행 중
# Qdrant·ES·원본 정리 실패 — 메타데이터가 남아 재시도 가능
REASON_STORE_ERROR = "store_error"


@dataclass(frozen=True)
class KbPurgeFailure:
    document_id: str
    reason: str


@dataclass(frozen=True)
class KbPurgeResult:
    kb_id: str
    documents_deleted: int
    qdrant_chunks: int
    es_chunks: int
    failed: tuple[KbPurgeFailure, ...]
    collection_deleted: bool
    kb_deleted: bool

    @property
    def complete(self) -> bool:
        return not self.failed


def collection_removable(name: str, other_active_users: int) -> bool:
    """자동 컬렉션(kb- 접두)이고 다른 active KB 가 쓰지 않을 때만 통째로 지운다."""
    return (
        bool(name)
        and KbQuickSetupPolicy.is_auto_collection(name)
        and other_active_users == 0
    )
