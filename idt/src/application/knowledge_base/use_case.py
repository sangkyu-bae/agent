"""KnowledgeBaseUseCase — 지식베이스 CRUD (knowledge-base-scoping Design §6.1)."""
from __future__ import annotations

import uuid

from src.domain.auth.entities import User, UserRole
from src.domain.document_revision.errors import RevisionModeNotAvailableError
from src.domain.document_revision.value_objects import RevisionMode
from src.domain.chunking_profile.interfaces import (
    ChunkingProfileRepositoryInterface,
)
from src.domain.chunking_profile.policy import ChunkingProfilePolicy
from src.domain.collection.permission_schemas import CollectionScope
from src.domain.department.interfaces import DepartmentRepositoryInterface
from src.domain.knowledge_base.custom_chunking import CustomChunkingPolicy
from src.domain.knowledge_base.entities import KnowledgeBase
from src.domain.collection.permission_interfaces import (
    CollectionPermissionRepositoryInterface,
)
from src.domain.knowledge_base.errors import KbScopeNarrowingBlockedError
from src.domain.knowledge_base.interfaces import (
    CollectionAssignerInterface,
    KbAgentUsageReaderInterface,
    KnowledgeBaseRepositoryInterface,
)
from src.domain.knowledge_base.policy import KnowledgeBasePolicy
from src.domain.knowledge_base.quick_setup_policy import KbQuickSetupPolicy
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class KnowledgeBaseUseCase:
    def __init__(
        self,
        kb_repo: KnowledgeBaseRepositoryInterface,
        policy: KnowledgeBasePolicy,
        assigner: CollectionAssignerInterface,
        dept_repo: DepartmentRepositoryInterface,
        logger: LoggerInterface,
        profile_repo: ChunkingProfileRepositoryInterface | None = None,
        usage_reader: KbAgentUsageReaderInterface | None = None,
        perm_repo: CollectionPermissionRepositoryInterface | None = None,
    ) -> None:
        self._kb_repo = kb_repo
        self._policy = policy
        self._assigner = assigner
        self._dept_repo = dept_repo
        self._logger = logger
        self._profile_repo = profile_repo
        # kb-scope-publish-sync §2.1 — 같은 요청 세션의 조회 포트·컬렉션 권한 저장소
        self._usage_reader = usage_reader
        self._perm_repo = perm_repo

    async def create(
        self,
        user: User,
        name: str,
        collection_name: str | None,
        scope: CollectionScope,
        department_id: str | None,
        description: str | None,
        request_id: str,
        use_clause_chunking: bool = False,
        chunking_profile_id: str | None = None,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
        use_custom_chunking: bool = False,
        custom_chunking_config: dict | None = None,
    ) -> KnowledgeBase:
        clean_name = self._policy.validate_name(name)
        dept_ids = await self._get_dept_ids(user, request_id)
        self._policy.validate_scope(scope, department_id, dept_ids)
        await self._validate_chunking(
            use_clause_chunking, chunking_profile_id,
            chunk_size, chunk_overlap, request_id,
            use_custom_chunking, custom_chunking_config,
        )
        if await self._kb_repo.exists_active_name(
            user.id, clean_name, request_id
        ):
            raise ValueError(
                f"Knowledge base '{clean_name}' already exists"
            )
        # agent-kb-quick-setup Design §9.4: kb_id 를 먼저 뽑아 자동 컬렉션
        # 이름(kb-{id8})의 재료로 넘긴다.
        kb_id = str(uuid.uuid4())
        assigned = await self._assigner.assign(
            user,
            collection_name,
            request_id,
            kb_id=kb_id,
            scope=scope,
            department_id=department_id,
        )
        kb = KnowledgeBase(
            id=kb_id,
            name=clean_name,
            description=description,
            owner_id=user.id,
            scope=scope,
            department_id=(
                department_id if scope == CollectionScope.DEPARTMENT else None
            ),
            collection_name=assigned,
            use_clause_chunking=use_clause_chunking,
            chunking_profile_id=chunking_profile_id,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            use_custom_chunking=use_custom_chunking,
            custom_chunking_config=custom_chunking_config,
        )
        try:
            saved = await self._kb_repo.save(kb, request_id)
        except Exception as e:
            # 자동 생성 컬렉션만 best-effort 정리(구현체가 판단). 원인 예외는 전파.
            self._logger.warning(
                "KnowledgeBase save failed — rolling back assigned collection",
                request_id=request_id,
                collection_name=assigned,
                exception=e,
            )
            await self._assigner.rollback(assigned, user, request_id)
            raise
        self._logger.info(
            "KnowledgeBase created",
            request_id=request_id,
            kb_id=kb.id,
            collection_name=assigned,
            scope=scope.value,
        )
        return saved

    async def list(self, user: User, request_id: str) -> list[KnowledgeBase]:
        if user.role == UserRole.ADMIN:
            return await self._kb_repo.find_all_active(request_id)
        dept_ids = await self._get_dept_ids(user, request_id)
        return await self._kb_repo.find_accessible(
            user.id, dept_ids, request_id
        )

    async def get(
        self, kb_id: str, user: User, request_id: str
    ) -> KnowledgeBase:
        kb = await self._find_or_raise(kb_id, request_id)
        dept_ids = await self._get_dept_ids(user, request_id)
        if not self._policy.can_read(user, kb, dept_ids):
            raise PermissionError(
                f"No read access to knowledge base '{kb_id}'"
            )
        return kb

    async def delete(self, kb_id: str, user: User, request_id: str) -> None:
        kb = await self._find_or_raise(kb_id, request_id)
        if not self._policy.can_delete(user, kb):
            raise PermissionError(
                f"No delete access to knowledge base '{kb_id}'"
            )
        await self._kb_repo.soft_delete(kb_id, request_id)
        self._logger.info(
            "KnowledgeBase soft-deleted (vectors remain until cleanup)",
            request_id=request_id,
            kb_id=kb_id,
        )

    async def update_chunking(
        self,
        kb_id: str,
        user: User,
        *,
        use_clause_chunking: bool,
        chunking_profile_id: str | None,
        chunk_size: int | None,
        chunk_overlap: int | None,
        use_custom_chunking: bool,
        custom_chunking_config: dict | None,
        request_id: str,
    ) -> KnowledgeBase:
        """청킹 설정 전체 교체 (kb-custom-chunking D7).

        신규 업로드부터 적용되며 기존 문서는 재청킹하지 않는다 (D10).
        """
        kb = await self._find_or_raise(kb_id, request_id)
        if not self._policy.can_manage_settings(user, kb):
            raise PermissionError(
                f"No settings access to knowledge base '{kb_id}'"
            )
        await self._validate_chunking(
            use_clause_chunking, chunking_profile_id,
            chunk_size, chunk_overlap, request_id,
            use_custom_chunking, custom_chunking_config,
        )
        await self._kb_repo.update_chunking(
            kb_id,
            use_clause_chunking=use_clause_chunking,
            chunking_profile_id=chunking_profile_id,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            use_custom_chunking=use_custom_chunking,
            custom_chunking_config=custom_chunking_config,
            request_id=request_id,
        )
        self._logger.info(
            "KnowledgeBase chunking settings updated",
            request_id=request_id,
            kb_id=kb_id,
        )
        return await self._find_or_raise(kb_id, request_id)

    async def update_revision_mode(
        self, kb_id: str, user: User, revision_mode: str, request_id: str
    ) -> KnowledgeBase:
        """document-revision §4.2 #10 — suggest 만 저장. auto 는 후속 사이클(422)."""
        kb = await self._find_or_raise(kb_id, request_id)
        if not self._policy.can_manage_settings(user, kb):
            raise PermissionError(
                f"No settings access to knowledge base '{kb_id}'"
            )
        try:
            mode = RevisionMode(revision_mode)
        except ValueError as e:
            raise ValueError(f"Unknown revision_mode '{revision_mode}'") from e
        if mode is RevisionMode.AUTO:
            raise RevisionModeNotAvailableError(
                "auto_not_available", "자동 개정 모드는 아직 사용할 수 없습니다"
            )
        await self._kb_repo.update_revision_mode(kb_id, mode.value, request_id)
        return await self._find_or_raise(kb_id, request_id)

    async def update_scope(
        self,
        kb_id: str,
        user: User,
        scope: CollectionScope,
        department_id: str | None,
        request_id: str,
    ) -> KnowledgeBase:
        """kb-scope-publish-sync §2.2 — KB 범위 변경 (소유자·ADMIN).

        좁히기는 더 넓게 공개된 사용 에이전트가 있으면 막는다(409).
        `kb-` 자동 생성 컬렉션이면 권한 행도 같은 범위로 — 같은 세션이라 함께 롤백된다.
        """
        kb = await self._find_or_raise(kb_id, request_id)
        if not self._policy.can_manage_settings(user, kb):
            raise PermissionError(f"No settings access to knowledge base '{kb_id}'")
        # Analysis G-6 — 같은 값이면 부서 검증 전에 그대로 (소속이 빠져도 422 아님)
        requested_dept = department_id if scope == CollectionScope.DEPARTMENT else None
        if (kb.scope, kb.department_id) == (scope, requested_dept):
            return kb
        dept_ids = await self._get_dept_ids(user, request_id)
        if user.role == UserRole.ADMIN and department_id:
            dept_ids = [*dept_ids, department_id]
        dept = self._policy.validate_scope_change(scope, department_id, dept_ids)
        await self._ensure_narrowing_allowed(kb, scope, request_id)
        await self._kb_repo.update_scope(kb_id, scope, dept, request_id)
        synced = await self._sync_collection_permission(kb, scope, dept, request_id)
        self._logger.info(
            "KnowledgeBase scope changed", request_id=request_id, kb_id=kb_id,
            before=kb.scope.value, after=scope.value, department_id=dept,
            collection_synced=synced,
        )
        return await self._find_or_raise(kb_id, request_id)

    async def _ensure_narrowing_allowed(
        self, kb: KnowledgeBase, scope: CollectionScope, request_id: str
    ) -> None:
        if not self._policy.is_narrowing(kb.scope, scope):
            return
        if self._usage_reader is None:
            raise RuntimeError("KB usage reader is not configured")  # fail-closed
        agents = await self._usage_reader.find_agents_using_kb(kb.id or "", request_id)
        blockers = self._policy.narrowing_blockers(scope, agents)
        if blockers:
            raise KbScopeNarrowingBlockedError(kb.id or "", blockers)

    async def _sync_collection_permission(
        self,
        kb: KnowledgeBase,
        scope: CollectionScope,
        department_id: str | None,
        request_id: str,
    ) -> bool:
        """자동 생성 컬렉션만 동반 변경.

        공유 컬렉션은 다른 KB 노출이 바뀌므로 건드리지 않는다.
        """
        name = kb.collection_name
        if self._perm_repo is None or not KbQuickSetupPolicy.is_auto_collection(name):
            return False
        if await self._perm_repo.find_by_collection_name(name, request_id) is None:
            self._logger.warning(
                "Auto collection has no permission row — KB scope only",
                request_id=request_id, kb_id=kb.id, collection_name=name,
            )
            return False
        await self._perm_repo.update_scope(name, scope, department_id, request_id)
        return True

    async def _validate_chunking(
        self,
        use_clause_chunking: bool,
        chunking_profile_id: str | None,
        chunk_size: int | None,
        chunk_overlap: int | None,
        request_id: str,
        use_custom_chunking: bool = False,
        custom_chunking_config: dict | None = None,
    ) -> None:
        """청킹 설정 검증 (clause-aware §7.3 + kb-custom-chunking V-06/V-07)."""
        CustomChunkingPolicy.validate_kb_settings(
            use_clause_chunking, use_custom_chunking, custom_chunking_config
        )
        has_override = (
            chunking_profile_id is not None
            or chunk_size is not None
            or chunk_overlap is not None
        )
        if not use_clause_chunking:
            if has_override:
                raise ValueError(
                    "chunking settings require use_clause_chunking=true"
                )
            return
        ChunkingProfilePolicy.validate_kb_override(chunk_size, chunk_overlap)
        if chunking_profile_id and self._profile_repo is not None:
            profile = await self._profile_repo.find_by_id(
                chunking_profile_id, request_id
            )
            if profile is None or profile.status != "active":
                raise ValueError(
                    f"Chunking profile '{chunking_profile_id}' not found"
                )

    async def _find_or_raise(
        self, kb_id: str, request_id: str
    ) -> KnowledgeBase:
        kb = await self._kb_repo.find_by_id(kb_id, request_id)
        if kb is None:
            raise ValueError(f"Knowledge base '{kb_id}' not found")
        return kb

    async def _get_dept_ids(self, user: User, request_id: str) -> list[str]:
        if user.id is None:
            return []
        depts = await self._dept_repo.find_departments_by_user(
            user.id, request_id
        )
        return [d.department_id for d in depts]
