"""KbCleanupUseCase — KB 삭제 시 소속 데이터 정리 (kb-delete-cleanup Design §5).

- delete_kb: 소유자·관리자 — 문서 모두 정리 성공 시 자동 컬렉션 삭제 후 KB deleted.
  일부 실패면 KB 를 남겨 다시 호출하면 남은 문서만 이어서 지운다.
- cleanup_deleted: 관리자 — 이미 deleted 인 KB 의 잔여물을 같은 경로로 정리.

문서 단건 가드는 active KB 만 통과시키므로 쓰지 않고, KB 단위 권한 확인 뒤
DeleteKbDocumentUseCase.delete_checked 를 직접 부른다(Design §1.2).
DB 예외는 잡지 않는다 — 세션이 무효라 요청을 실패시키고 재시도로 이어간다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.exc import SQLAlchemyError

from src.application.knowledge_base.content_browse_guard import KbDocumentContext
from src.application.knowledge_base.delete_document_use_case import (
    DeleteKbDocumentUseCase,
)
from src.domain.auth.entities import User, UserRole
from src.domain.doc_browse.interfaces import DocumentMetadataRepositoryInterface
from src.domain.doc_browse.schemas import KbDocumentSummary
from src.domain.knowledge_base.cleanup import (
    REASON_BUSY,
    REASON_STORE_ERROR,
    KbPurgeFailure,
    KbPurgeResult,
    collection_removable,
)
from src.domain.knowledge_base.entities import KnowledgeBase
from src.domain.knowledge_base.interfaces import KnowledgeBaseRepositoryInterface
from src.domain.knowledge_base.policy import KnowledgeBasePolicy
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.mysql.schemas import MySQLPaginationParams

if TYPE_CHECKING:
    from src.application.collection.use_case import CollectionManagementUseCase


class KbCleanupUseCase:
    _PAGE_SIZE = 100

    def __init__(
        self,
        kb_repo: KnowledgeBaseRepositoryInterface,
        document_repo: DocumentMetadataRepositoryInterface,
        document_deleter: DeleteKbDocumentUseCase,
        collections: CollectionManagementUseCase,
        policy: KnowledgeBasePolicy,
        logger: LoggerInterface,
    ) -> None:
        self._kb_repo = kb_repo
        self._docs = document_repo
        self._deleter = document_deleter
        self._collections = collections
        self._policy = policy
        self._logger = logger

    async def delete_kb(self, kb_id: str, user: User, request_id: str) -> KbPurgeResult:
        kb = await self._kb_repo.find_by_id(kb_id, request_id)
        if kb is None:
            raise ValueError(f"Knowledge base '{kb_id}' not found")
        if not self._policy.can_delete(user, kb):
            raise PermissionError(f"No delete access to knowledge base '{kb_id}'")
        return await self._purge(kb, user, request_id, soft_delete=True)

    async def cleanup_deleted(
        self, user: User, kb_ids: list[str] | None, request_id: str
    ) -> list[KbPurgeResult]:
        if user.role != UserRole.ADMIN:
            raise PermissionError("Only admins can clean up deleted knowledge bases")
        targets = await self._kb_repo.find_deleted(request_id, kb_ids=kb_ids)
        return [
            await self._purge(kb, user, request_id, soft_delete=False) for kb in targets
        ]

    async def _purge(
        self, kb: KnowledgeBase, user: User, request_id: str, *, soft_delete: bool
    ) -> KbPurgeResult:
        deleted = qdrant = es = 0
        failed: list[KbPurgeFailure] = []
        for doc in await self._all_documents(kb.id or "", request_id):
            outcome = await self._purge_one(kb, doc, user, request_id)
            if isinstance(outcome, KbPurgeFailure):
                failed.append(outcome)
                continue
            deleted, qdrant, es = deleted + 1, qdrant + outcome[0], es + outcome[1]
        collection_deleted = kb_deleted = False
        if not failed:
            collection_deleted = await self._drop_collection(kb, user, request_id)
            if soft_delete:
                await self._kb_repo.soft_delete(kb.id or "", request_id)
            kb_deleted = True
        result = KbPurgeResult(
            kb.id or "",
            deleted,
            qdrant,
            es,
            tuple(failed),
            collection_deleted,
            kb_deleted,
        )
        self._log(result, request_id)
        return result

    async def _all_documents(
        self, kb_id: str, request_id: str
    ) -> list[KbDocumentSummary]:
        """삭제 중 offset 이 밀리지 않게 목록을 먼저 모두 모은다 (superseded 포함)."""
        items: list[KbDocumentSummary] = []
        offset = 0
        while True:
            page = await self._docs.find_by_kb_id(
                kb_id,
                request_id,
                pagination=MySQLPaginationParams(limit=self._PAGE_SIZE, offset=offset),
            )
            items.extend(page.items)
            offset += self._PAGE_SIZE
            if not page.items or offset >= page.total:
                return items

    async def _purge_one(
        self, kb: KnowledgeBase, doc: KbDocumentSummary, user: User, request_id: str
    ) -> tuple[int, int] | KbPurgeFailure:
        try:
            await self._deleter.ensure_not_busy(doc.document_id, request_id)
            result = await self._deleter.delete_checked(
                self._context(kb, doc), user, request_id
            )
        except DeleteKbDocumentUseCase.DocumentBusyError:
            return KbPurgeFailure(doc.document_id, REASON_BUSY)
        except SQLAlchemyError:
            raise
        except Exception as e:  # noqa: BLE001 — 저장소 실패는 세고 다음 문서로
            self._logger.error(
                "KB cleanup document failed",
                exception=e,
                request_id=request_id,
                kb_id=kb.id,
                document_id=doc.document_id,
            )
            return KbPurgeFailure(doc.document_id, REASON_STORE_ERROR)
        return result.deleted_qdrant_chunks, result.deleted_es_chunks

    @staticmethod
    def _context(kb: KnowledgeBase, doc: KbDocumentSummary) -> KbDocumentContext:
        return KbDocumentContext(
            kb_id=kb.id or "",
            document_id=doc.document_id,
            collection_name=kb.collection_name,
            filename=doc.filename,
            chunk_strategy=doc.chunk_strategy,
            kb=kb,
            uploader_id=doc.user_id,
        )

    async def _drop_collection(
        self, kb: KnowledgeBase, user: User, request_id: str
    ) -> bool:
        """자동 컬렉션만, 다른 active KB 가 안 쓸 때만. 실패해도 KB 삭제는 진행."""
        others = await self._kb_repo.count_active_by_collection(
            kb.collection_name, kb.id or "", request_id
        )
        if not collection_removable(kb.collection_name, others):
            return False
        try:
            return await self._collections.purge_collection(
                kb.collection_name, request_id, user_id=str(user.id)
            )
        except SQLAlchemyError:
            raise
        except Exception as e:  # noqa: BLE001 — 문서는 이미 비었다, 컬렉션만 남김
            self._logger.warning(
                "KB cleanup collection not deleted",
                request_id=request_id,
                kb_id=kb.id,
                collection_name=kb.collection_name,
                reason=str(e),
            )
            return False

    def _log(self, result: KbPurgeResult, request_id: str) -> None:
        self._logger.info(
            "KB cleanup finished",
            request_id=request_id,
            kb_id=result.kb_id,
            documents_deleted=result.documents_deleted,
            failed=len(result.failed),
            collection_deleted=result.collection_deleted,
            kb_deleted=result.kb_deleted,
        )
