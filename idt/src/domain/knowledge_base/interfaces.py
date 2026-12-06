"""Knowledge Base domain interfaces."""
from abc import ABC, abstractmethod
from dataclasses import dataclass

from src.domain.auth.entities import User
from src.domain.collection.permission_schemas import CollectionScope
from src.domain.knowledge_base.entities import KnowledgeBase


class KnowledgeBaseRepositoryInterface(ABC):
    @abstractmethod
    async def save(self, kb: KnowledgeBase, request_id: str) -> KnowledgeBase:
        ...

    @abstractmethod
    async def find_by_id(
        self, kb_id: str, request_id: str
    ) -> KnowledgeBase | None:
        """active 상태인 지식베이스만 반환한다."""
        ...

    @abstractmethod
    async def find_all_active(self, request_id: str) -> list[KnowledgeBase]:
        ...

    @abstractmethod
    async def find_accessible(
        self, owner_id: int, dept_ids: list[str], request_id: str
    ) -> list[KnowledgeBase]:
        """본인 소유 + 소속 부서 DEPARTMENT + PUBLIC (active만)."""
        ...

    @abstractmethod
    async def exists_active_name(
        self, owner_id: int, name: str, request_id: str
    ) -> bool:
        ...

    @abstractmethod
    async def soft_delete(self, kb_id: str, request_id: str) -> None:
        ...

    @abstractmethod
    async def find_deleted(
        self, request_id: str, kb_ids: list[str] | None = None
    ) -> list[KnowledgeBase]:
        """kb-delete-cleanup §3.2 — status=deleted KB (관리자 일괄 정리 대상)."""
        ...

    @abstractmethod
    async def count_active_by_collection(
        self, collection_name: str, exclude_kb_id: str, request_id: str
    ) -> int:
        """kb-delete-cleanup §3.2 — 같은 컬렉션을 쓰는 다른 active KB 수."""
        ...

    @abstractmethod
    async def update_chunking(
        self,
        kb_id: str,
        *,
        use_clause_chunking: bool,
        chunking_profile_id: str | None,
        chunk_size: int | None,
        chunk_overlap: int | None,
        use_custom_chunking: bool,
        custom_chunking_config: dict | None,
        request_id: str,
    ) -> None:
        """청킹 설정 6개 컬럼만 전체 교체 (kb-custom-chunking D7/D8)."""
        ...

    @abstractmethod
    async def update_revision_mode(
        self, kb_id: str, revision_mode: str, request_id: str
    ) -> None:
        """document-revision §4.2 #10: 개정 판정 모드 컬럼만 갱신."""
        ...

    @abstractmethod
    async def update_scope(
        self,
        kb_id: str,
        scope: CollectionScope,
        department_id: str | None,
        request_id: str,
    ) -> None:
        """kb-scope-publish-sync §3.1: 범위·부서 컬럼만 갱신."""
        ...


@dataclass(frozen=True)
class KbAgentRef:
    """KB 를 도구로 쓰는 활성 에이전트 (kb-scope-publish-sync §3.1)."""

    agent_id: str
    name: str
    visibility: str
    user_id: str


class KbAgentUsageReaderInterface(ABC):
    """knowledge_base → agent_builder 저장소 직접 의존을 끊는 조회 포트."""

    @abstractmethod
    async def find_agents_using_kb(
        self, kb_id: str, request_id: str
    ) -> list[KbAgentRef]:
        """status=active 에이전트 중 도구 설정 kb_id 가 같은 것 (중복 제거)."""
        ...


class CollectionAssignerInterface(ABC):
    """KB가 사용할 물리 컬렉션 결정 전략 (Design D6).

    현재: 사용자 선택형(UserSelectedCollectionAssigner).
    추후: 관리자 매핑형으로 구현체 교체 가능.
    """

    @abstractmethod
    async def assign(
        self,
        user: User,
        requested_collection: str | None,
        request_id: str,
        *,
        kb_id: str | None = None,
        scope: "CollectionScope | None" = None,
        department_id: str | None = None,
    ) -> str:
        """agent-kb-quick-setup: kb_id/scope/department_id 는
        자동 배정 구현만 쓴다(additive)."""

    async def rollback(self, collection_name: str, user: User, request_id: str) -> None:
        """KB 저장 실패 시 배정 취소(best-effort).

        기본은 no-op — 사용자 선택 컬렉션은 건드리지 않는다.
        """
        return None
