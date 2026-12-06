"""KnowledgeBasePolicy — 지식베이스 이름 검증 및 스코프 권한 판정.

collection_permissions와 독립된 KB 전용 판정 (knowledge-base-scoping Design D7).
PUBLIC 쓰기는 소유자만 허용 (D8 — CollectionPermissionPolicy.can_write와 동형).
"""
import re

from src.domain.agent_builder.policies import VISIBILITY_RANK, VisibilityPolicy
from src.domain.auth.entities import User, UserRole
from src.domain.collection.permission_schemas import CollectionScope
from src.domain.knowledge_base.entities import KnowledgeBase
from src.domain.knowledge_base.interfaces import KbAgentRef

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

# kb-scope-publish-sync §3.1 — 범위 등급, 에이전트 공개 범위 → 필요한 KB 범위
SCOPE_RANK: dict[CollectionScope, int] = {
    CollectionScope.PERSONAL: 0,
    CollectionScope.DEPARTMENT: 1,
    CollectionScope.PUBLIC: 2,
}
_VISIBILITY_TO_SCOPE: dict[str, CollectionScope] = {
    "private": CollectionScope.PERSONAL,
    "department": CollectionScope.DEPARTMENT,
    "public": CollectionScope.PUBLIC,
}


class KnowledgeBasePolicy:
    MAX_NAME_LENGTH = 100

    @staticmethod
    def validate_name(name: str) -> str:
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("Knowledge base name must not be empty")
        if len(cleaned) > KnowledgeBasePolicy.MAX_NAME_LENGTH:
            raise ValueError(
                f"Knowledge base name max {KnowledgeBasePolicy.MAX_NAME_LENGTH} chars"
            )
        if _CONTROL_CHARS.search(cleaned):
            raise ValueError("Knowledge base name must not contain control characters")
        return cleaned

    @staticmethod
    def can_read(
        user: User, kb: KnowledgeBase, user_dept_ids: list[str]
    ) -> bool:
        return KnowledgeBasePolicy.can_read_ref(
            user.id, user.role, kb, user_dept_ids
        )

    @staticmethod
    def can_read_ref(
        user_id: int | None,
        role: UserRole,
        kb: KnowledgeBase,
        user_dept_ids: list[str],
    ) -> bool:
        """User 엔티티 없이 식별자만으로 읽기권한 판정 (kb-rag-filter D3).

        에이전트 빌더 UseCase처럼 user_id/role만 가진 호출자용 —
        can_read와 단일 규칙을 공유한다.
        """
        if role == UserRole.ADMIN:
            return True
        if kb.scope == CollectionScope.PUBLIC:
            return True
        if kb.scope == CollectionScope.PERSONAL:
            return user_id is not None and kb.owner_id == user_id
        if kb.scope == CollectionScope.DEPARTMENT:
            return kb.department_id in user_dept_ids
        return False

    @staticmethod
    def can_write(
        user: User, kb: KnowledgeBase, user_dept_ids: list[str]
    ) -> bool:
        if user.role == UserRole.ADMIN:
            return True
        if kb.scope == CollectionScope.PERSONAL:
            return kb.owner_id == user.id
        if kb.scope == CollectionScope.DEPARTMENT:
            return kb.department_id in user_dept_ids
        if kb.scope == CollectionScope.PUBLIC:
            return kb.owner_id == user.id
        return False

    @staticmethod
    def can_delete(user: User, kb: KnowledgeBase) -> bool:
        if user.role == UserRole.ADMIN:
            return True
        return kb.owner_id == user.id

    @staticmethod
    def can_delete_document(
        user: User, kb: KnowledgeBase, uploader_id: str
    ) -> bool:
        """문서 삭제 — 소유자/ADMIN/업로더 본인 (kb-document-management FR-02).

        uploader_id는 document_metadata.user_id(문자열)다.
        """
        if KnowledgeBasePolicy.can_delete(user, kb):
            return True
        return (
            bool(uploader_id)
            and user.id is not None
            and uploader_id == str(user.id)
        )

    @staticmethod
    def can_manage_settings(user: User, kb: KnowledgeBase) -> bool:
        """청킹 등 KB 구조 설정 변경 — 소유자/ADMIN만 (kb-custom-chunking D9)."""
        return KnowledgeBasePolicy.can_delete(user, kb)

    @staticmethod
    def validate_scope(
        scope: CollectionScope,
        department_id: str | None,
        user_dept_ids: list[str],
    ) -> None:
        if scope != CollectionScope.DEPARTMENT:
            return
        if not department_id:
            raise ValueError("department_id is required for DEPARTMENT scope")
        if department_id not in user_dept_ids:
            raise ValueError("Cannot assign to a department you don't belong to")

    # ── kb-scope-publish-sync §3.1 ─────────────────────────────────────

    @staticmethod
    def can_manage_settings_ref(
        user_id: int | None, role: UserRole, kb: KnowledgeBase
    ) -> bool:
        """User 엔티티 없는 호출자용 — can_manage_settings 와 같은 규칙."""
        if role == UserRole.ADMIN:
            return True
        return user_id is not None and kb.owner_id == user_id

    @staticmethod
    def validate_scope_change(
        new_scope: CollectionScope,
        department_id: str | None,
        user_dept_ids: list[str],
    ) -> str | None:
        """생성과 같은 부서 규칙. DEPARTMENT 가 아니면 부서를 비운다(None)."""
        KnowledgeBasePolicy.validate_scope(new_scope, department_id, user_dept_ids)
        return department_id if new_scope == CollectionScope.DEPARTMENT else None

    @staticmethod
    def is_narrowing(old: CollectionScope, new: CollectionScope) -> bool:
        """등급 하락만 좁히기 — 같은 등급의 부서 변경은 아니다."""
        return SCOPE_RANK[new] < SCOPE_RANK[old]

    @staticmethod
    def narrowing_blockers(
        new_scope: CollectionScope, agents: list[KbAgentRef]
    ) -> list[KbAgentRef]:
        """새 범위가 허용하는 최대 공개 범위보다 넓게 공개된 에이전트."""
        limit = VISIBILITY_RANK[
            VisibilityPolicy.max_visibility_for_scopes([new_scope.value])
        ]
        return [a for a in agents if VISIBILITY_RANK.get(a.visibility, 0) > limit]

    @staticmethod
    def scope_for_visibility(visibility: str) -> CollectionScope:
        """에이전트 공개 범위를 허용하는 최소 KB 범위.

        프론트 scopeForVisibility 와 같은 표.
        """
        return _VISIBILITY_TO_SCOPE[visibility]
