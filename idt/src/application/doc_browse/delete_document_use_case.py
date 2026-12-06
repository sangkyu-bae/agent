from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from qdrant_client import models

from src.domain.collection.schemas import ActionType
from src.domain.doc_browse.policies import DocumentDeletePolicy
from src.domain.doc_browse.schemas import DeleteDocumentResult
from src.domain.extension_hooks import DocumentDeletedEvent, ExtensionHooks

if TYPE_CHECKING:
    from qdrant_client import AsyncQdrantClient

    from src.application.collection.activity_log_service import ActivityLogService
    from src.application.collection.permission_service import (
        CollectionPermissionService,
    )
    from src.domain.doc_browse.interfaces import (
        DocumentMetadataRepositoryInterface,
    )
    from src.domain.elasticsearch.interfaces import (
        ElasticsearchRepositoryInterface,
    )
    from src.domain.logging.interfaces.logger_interface import LoggerInterface


class DeleteDocumentUseCase:

    class DocumentNotFoundError(Exception):
        pass

    class PermissionDeniedError(Exception):
        pass

    class StoreDeleteFailedError(Exception):
        pass

    def __init__(
        self,
        document_metadata_repo: DocumentMetadataRepositoryInterface,
        qdrant_client: AsyncQdrantClient,
        es_repo: ElasticsearchRepositoryInterface,
        es_index: str,
        permission_service: CollectionPermissionService,
        activity_log_service: ActivityLogService,
        policy: DocumentDeletePolicy,
        logger: LoggerInterface,
        extension_hooks: ExtensionHooks | None = None,
        original_sink: Any | None = None,
    ) -> None:
        # graph-rag-foundation §6.2: 저장소 삭제 뒤 확장 훅(그래프 정리 등).
        # 미등록 = 무동작.
        self._extension_hooks = extension_hooks
        # source-passage-viewer §11.2 #4 — duck typing(delete). None = 원본 보관 없음.
        self._original_sink = original_sink
        self._metadata_repo = document_metadata_repo
        self._qdrant_client = qdrant_client
        self._es_repo = es_repo
        self._es_index = es_index
        self._permission_service = permission_service
        self._activity_log_service = activity_log_service
        self._policy = policy
        self._logger = logger

    async def execute_single(
        self,
        collection_name: str,
        document_id: str,
        user_id: str,
        user_role: str = "user",
    ) -> DeleteDocumentResult:
        request_id = str(uuid.uuid4())
        self._logger.info(
            "Delete document started",
            request_id=request_id,
            collection=collection_name,
            document_id=document_id,
            user_id=user_id,
        )

        metadata = await self._metadata_repo.find_by_document_id(
            document_id, request_id
        )
        if metadata is None:
            raise self.DocumentNotFoundError(
                f"Document not found: {document_id}"
            )

        await self._check_permission(
            collection_name, user_id, user_role, metadata, request_id
        )

        deleted_qdrant = await self._delete_qdrant_chunks(
            collection_name, document_id
        )

        deleted_es = await self._delete_es_chunks(document_id, request_id)

        await self._metadata_repo.delete_by_document_id(
            document_id, request_id
        )

        await self._log_activity(
            collection_name, document_id, metadata.filename,
            deleted_qdrant, user_id, request_id,
        )
        await self._notify_deleted(
            document_id, metadata.kb_id, collection_name, request_id
        )

        self._logger.info(
            "Delete document completed",
            request_id=request_id,
            document_id=document_id,
            deleted_qdrant=deleted_qdrant,
            deleted_es=deleted_es,
        )

        return DeleteDocumentResult(
            document_id=document_id,
            collection_name=collection_name,
            filename=metadata.filename,
            deleted_qdrant_chunks=deleted_qdrant,
            deleted_es_chunks=deleted_es,
            status="deleted",
        )

    async def delete_verified(
        self,
        collection_name: str,
        document_id: str,
        filename: str,
        user_id: str,
        request_id: str,
        extra_detail: dict[str, Any] | None = None,
    ) -> DeleteDocumentResult:
        """호출자가 권한을 검증한 문서를 엄격하게 삭제한다.

        권한을 검사하지 않으므로 호출은 DeleteKbDocumentUseCase로 제한한다(§7).
        저장소 삭제가 모두 성공해야 메타데이터를 지워 재시도 경로를 남긴다.
        """
        deleted_qdrant, deleted_es = await self._purge_stores_strict(
            collection_name, document_id, request_id
        )
        await self._metadata_repo.delete_by_document_id(
            document_id, request_id
        )
        await self._log_activity(
            collection_name, document_id, filename,
            deleted_qdrant, user_id, request_id,
            extra_detail=extra_detail,
        )
        await self._notify_deleted(
            document_id, (extra_detail or {}).get("kb_id"), collection_name, request_id
        )
        self._logger.info(
            "Verified document delete completed",
            request_id=request_id,
            document_id=document_id,
            deleted_qdrant=deleted_qdrant,
            deleted_es=deleted_es,
        )
        return DeleteDocumentResult(
            document_id=document_id,
            collection_name=collection_name,
            filename=filename,
            deleted_qdrant_chunks=deleted_qdrant,
            deleted_es_chunks=deleted_es,
            status="deleted",
        )

    async def execute_batch(
        self,
        collection_name: str,
        document_ids: list[str],
        user_id: str,
        user_role: str = "user",
    ) -> dict[str, Any]:
        request_id = str(uuid.uuid4())
        self._logger.info(
            "Batch delete started",
            request_id=request_id,
            collection=collection_name,
            count=len(document_ids),
        )

        await self._pre_validate_permissions(
            collection_name, document_ids, user_id, user_role, request_id
        )

        results: list[dict[str, Any]] = []
        success_count = 0
        failure_count = 0

        for doc_id in document_ids:
            try:
                result = await self.execute_single(
                    collection_name, doc_id, user_id, user_role
                )
                results.append({
                    "document_id": result.document_id,
                    "status": "deleted",
                    "deleted_qdrant_chunks": result.deleted_qdrant_chunks,
                    "deleted_es_chunks": result.deleted_es_chunks,
                    "filename": result.filename,
                    "error": None,
                })
                success_count += 1
            except Exception as e:
                self._logger.warning(
                    "Batch delete item failed",
                    document_id=doc_id,
                    exception=e,
                )
                results.append({
                    "document_id": doc_id,
                    "status": "failed",
                    "deleted_qdrant_chunks": 0,
                    "deleted_es_chunks": 0,
                    "filename": "",
                    "error": str(e),
                })
                failure_count += 1

        return {
            "total": len(document_ids),
            "success_count": success_count,
            "failure_count": failure_count,
            "results": results,
        }

    async def _check_permission(
        self,
        collection_name: str,
        user_id: str,
        user_role: str,
        metadata: Any,
        request_id: str,
    ) -> None:
        perm = await self._permission_service.find_permission(
            collection_name, request_id
        )
        owner_id = perm.owner_id if perm else None

        if not self._policy.can_delete(
            user_id=user_id,
            user_role=user_role,
            document_metadata=metadata,
            collection_owner_id=owner_id,
        ):
            raise self.PermissionDeniedError(
                "No permission to delete document"
            )

    async def _pre_validate_permissions(
        self,
        collection_name: str,
        document_ids: list[str],
        user_id: str,
        user_role: str,
        request_id: str,
    ) -> None:
        perm = await self._permission_service.find_permission(
            collection_name, request_id
        )
        owner_id = perm.owner_id if perm else None

        for doc_id in document_ids:
            metadata = await self._metadata_repo.find_by_document_id(
                doc_id, request_id
            )
            if metadata is None:
                continue
            if not self._policy.can_delete(
                user_id=user_id,
                user_role=user_role,
                document_metadata=metadata,
                collection_owner_id=owner_id,
            ):
                raise self.PermissionDeniedError(
                    f"No permission to delete document: {doc_id}"
                )

    async def _notify_deleted(
        self,
        document_id: str,
        kb_id: str | None,
        collection_name: str,
        request_id: str,
    ) -> None:
        """확장 훅 통지 — 실패는 로그만 남기고 삭제 결과를 바꾸지 않는다 (§6.2)."""
        await self._delete_original(document_id, request_id)
        hook = self._extension_hooks.deletion if self._extension_hooks else None
        if hook is None:
            return
        event = DocumentDeletedEvent(
            document_id=document_id, kb_id=kb_id, collection_name=collection_name
        )
        try:
            await hook.on_document_deleted(event, request_id)
        except Exception as e:
            self._logger.error(
                "Deletion hook failed (delete unaffected)",
                request_id=request_id,
                document_id=document_id,
                exception=e,
            )

    async def _delete_original(self, document_id: str, request_id: str) -> None:
        """보관 원본 삭제 (source-passage-viewer §2.2) — 저장소 삭제가 끝난 뒤에만 온다.

        단건·검증·일괄 삭제가 모두 _notify_deleted 를 지나므로 이 한 지점에서 처리한다.
        """
        if self._original_sink is None:
            return
        try:
            await self._original_sink.delete(document_id, request_id)
        except Exception as e:
            self._logger.warning(
                "Original sink delete raised (delete unaffected)",
                request_id=request_id, document_id=document_id, exception=e,
            )

    async def _delete_qdrant_chunks(
        self, collection_name: str, document_id: str
    ) -> int:
        # kb-delete-cleanup — 컬렉션이 이미 없으면 지울 청크도 없다.
        # count 가 404 로 실패해 메타데이터가 영영 안 지워지는 것을 막는다.
        if not await self._qdrant_client.collection_exists(collection_name):
            return 0
        qdrant_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="document_id",
                    match=models.MatchValue(value=document_id),
                )
            ]
        )
        count_result = await self._qdrant_client.count(
            collection_name=collection_name,
            count_filter=qdrant_filter,
            exact=True,
        )
        deleted_count = count_result.count

        await self._qdrant_client.delete(
            collection_name=collection_name,
            points_selector=models.FilterSelector(filter=qdrant_filter),
        )
        return deleted_count

    async def _delete_es_chunks(
        self, document_id: str, request_id: str
    ) -> int:
        try:
            return await self._delete_es_by_document(document_id, request_id)
        except Exception as e:
            self._logger.warning(
                "ES delete failed, continuing",
                exception=e,
                document_id=document_id,
            )
            return 0

    async def _delete_es_by_document(
        self, document_id: str, request_id: str
    ) -> int:
        query = {"match": {"document_id": document_id}}
        return await self._es_repo.delete_by_query(
            self._es_index, query, request_id
        )

    async def _purge_stores_strict(
        self, collection_name: str, document_id: str, request_id: str
    ) -> tuple[int, int]:
        try:
            deleted_qdrant = await self._delete_qdrant_chunks(
                collection_name, document_id
            )
            deleted_es = await self._delete_es_by_document(
                document_id, request_id
            )
        except Exception as e:
            self._logger.error(
                "Document store delete failed",
                exception=e,
                request_id=request_id,
                document_id=document_id,
            )
            raise self.StoreDeleteFailedError(
                f"Store delete failed: {document_id}"
            ) from e
        return deleted_qdrant, deleted_es

    async def _log_activity(
        self,
        collection_name: str,
        document_id: str,
        filename: str,
        deleted_chunks: int,
        user_id: str,
        request_id: str,
        extra_detail: dict[str, Any] | None = None,
    ) -> None:
        try:
            await self._activity_log_service.log(
                collection_name=collection_name,
                action=ActionType.DELETE_DOCUMENT,
                request_id=request_id,
                user_id=user_id,
                detail={
                    "document_id": document_id,
                    "filename": filename,
                    "deleted_chunks_count": deleted_chunks,
                    **(extra_detail or {}),
                },
            )
        except Exception as e:
            self._logger.warning(
                "Activity log failed, continuing",
                exception=e,
                document_id=document_id,
            )
