"""kb-delete-cleanup Design §5 — KbCleanupUseCase (C2~C7)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import OperationalError
from src.application.knowledge_base.cleanup_use_case import KbCleanupUseCase
from src.application.knowledge_base.delete_document_use_case import (
    DeleteKbDocumentUseCase,
)
from src.domain.auth.entities import User, UserRole, UserStatus
from src.domain.collection.permission_schemas import CollectionScope
from src.domain.doc_browse.schemas import DeleteDocumentResult, KbDocumentSummary
from src.domain.knowledge_base.entities import KnowledgeBase
from src.domain.knowledge_base.policy import KnowledgeBasePolicy
from src.domain.mysql.schemas import MySQLPageResult

pytestmark = pytest.mark.asyncio


def _user(user_id: int = 1, role: UserRole = UserRole.USER) -> User:
    return User(
        email="t@t.com",
        password_hash="h",
        role=role,
        status=UserStatus.APPROVED,
        id=user_id,
    )


ADMIN = _user(9, UserRole.ADMIN)


def _kb(kb_id="kb-1", collection="kb-11111111", owner_id=1, status="active"):
    return KnowledgeBase(
        id=kb_id,
        name="규정집",
        owner_id=owner_id,
        scope=CollectionScope.PERSONAL,
        collection_name=collection,
        status=status,
    )


def _doc(doc_id: str) -> KbDocumentSummary:
    return KbDocumentSummary(
        document_id=doc_id,
        filename=f"{doc_id}.pdf",
        chunk_count=3,
        chunk_strategy="parent_child",
        created_at=None,
        user_id="2",
    )


def _page(items, total=None, limit=100, offset=0):
    return MySQLPageResult(
        items=items,
        total=len(items) if total is None else total,
        limit=limit,
        offset=offset,
    )


def _result(doc_id: str) -> DeleteDocumentResult:
    return DeleteDocumentResult(
        document_id=doc_id,
        collection_name="kb-11111111",
        filename=f"{doc_id}.pdf",
        deleted_qdrant_chunks=3,
        deleted_es_chunks=2,
        status="deleted",
    )


def _make(kb=None, docs=(), deleted=(), shared=0):
    kb_repo = AsyncMock()
    kb_repo.find_by_id.return_value = kb if kb is not None else _kb()
    kb_repo.find_deleted.return_value = list(deleted)
    kb_repo.count_active_by_collection.return_value = shared
    doc_repo = AsyncMock()
    doc_repo.find_by_kb_id.return_value = _page(list(docs))
    deleter = AsyncMock()
    deleter.ensure_not_busy = AsyncMock(return_value=None)
    deleter.delete_checked.side_effect = lambda ctx, user, rid: _result(ctx.document_id)
    collections = AsyncMock()
    uc = KbCleanupUseCase(
        kb_repo=kb_repo,
        document_repo=doc_repo,
        document_deleter=deleter,
        collections=collections,
        policy=KnowledgeBasePolicy(),
        logger=MagicMock(),
    )
    return uc, kb_repo, doc_repo, deleter, collections


async def test_c2_deletes_all_documents_then_collection_then_kb():
    uc, kb_repo, _, deleter, collections = _make(
        docs=[_doc("d1"), _doc("d2"), _doc("d3")]
    )
    r = await uc.delete_kb("kb-1", _user(), "rid")
    assert deleter.delete_checked.await_count == 3
    ctx = deleter.delete_checked.await_args_list[0].args[0]
    assert (ctx.kb_id, ctx.collection_name, ctx.document_id) == (
        "kb-1",
        "kb-11111111",
        "d1",
    )
    collections.purge_collection.assert_awaited_once()
    assert collections.purge_collection.await_args.args[0] == "kb-11111111"
    kb_repo.soft_delete.assert_awaited_once_with("kb-1", "rid")
    assert (r.documents_deleted, r.qdrant_chunks, r.es_chunks) == (3, 9, 6)
    assert r.complete and r.collection_deleted and r.kb_deleted


async def test_c2_collects_every_page_before_deleting():
    uc, _, doc_repo, deleter, _ = _make()
    pages = [
        _page([_doc("d1")], total=2, limit=1, offset=0),
        _page([_doc("d2")], total=2, limit=1, offset=1),
    ]
    doc_repo.find_by_kb_id.side_effect = pages
    uc._PAGE_SIZE = 1
    await uc.delete_kb("kb-1", _user(), "rid")
    assert deleter.delete_checked.await_count == 2
    assert doc_repo.find_by_kb_id.await_args_list[1].kwargs["pagination"].offset == 1


async def test_c3_partial_failure_keeps_kb_and_collection():
    uc, kb_repo, _, deleter, collections = _make(
        docs=[_doc("d1"), _doc("d2"), _doc("d3")]
    )

    async def busy(doc_id, rid):
        if doc_id == "d1":
            raise DeleteKbDocumentUseCase.DocumentBusyError("busy")

    deleter.ensure_not_busy.side_effect = busy

    def delete(ctx, user, rid):
        if ctx.document_id == "d2":
            raise RuntimeError("qdrant down")
        return _result(ctx.document_id)

    deleter.delete_checked.side_effect = delete
    r = await uc.delete_kb("kb-1", _user(), "rid")
    assert r.documents_deleted == 1
    assert [(f.document_id, f.reason) for f in r.failed] == [
        ("d1", "busy"),
        ("d2", "store_error"),
    ]
    assert not r.kb_deleted and not r.collection_deleted
    kb_repo.soft_delete.assert_not_awaited()
    collections.purge_collection.assert_not_awaited()


async def test_c4_shared_collections_are_never_deleted():
    uc, kb_repo, _, _, collections = _make(
        kb=_kb(collection="wiki_knowledge"), docs=[_doc("d1")]
    )
    r = await uc.delete_kb("kb-1", _user(), "rid")
    collections.purge_collection.assert_not_awaited()
    assert r.kb_deleted and not r.collection_deleted
    uc, _, _, _, collections = _make(docs=[_doc("d1")], shared=1)
    r = await uc.delete_kb("kb-1", _user(), "rid")
    collections.purge_collection.assert_not_awaited()
    assert r.kb_deleted


async def test_c5_permission_missing_and_empty_kb():
    uc, kb_repo, *_ = _make()
    with pytest.raises(PermissionError):
        await uc.delete_kb("kb-1", _user(2), "rid")
    kb_repo.find_by_id.return_value = None
    with pytest.raises(ValueError):
        await uc.delete_kb("kb-1", _user(), "rid")
    uc, kb_repo, _, deleter, collections = _make(docs=[])
    r = await uc.delete_kb("kb-1", _user(), "rid")
    deleter.delete_checked.assert_not_awaited()
    collections.purge_collection.assert_awaited_once()
    assert r.kb_deleted and r.documents_deleted == 0


async def test_c5_collection_delete_failure_still_deletes_kb():
    uc, kb_repo, _, _, collections = _make(docs=[_doc("d1")])
    collections.purge_collection.side_effect = RuntimeError("qdrant down")
    r = await uc.delete_kb("kb-1", _user(), "rid")
    assert r.kb_deleted and not r.collection_deleted
    kb_repo.soft_delete.assert_awaited_once()


async def test_c6_cleanup_deleted_is_admin_only_and_does_not_soft_delete():
    old = [
        _kb("kb-a", "kb-aaaaaaaa", status="deleted"),
        _kb("kb-b", "wiki_knowledge", status="deleted"),
    ]
    uc, kb_repo, doc_repo, deleter, collections = _make(docs=[_doc("d1")], deleted=old)
    with pytest.raises(PermissionError):
        await uc.cleanup_deleted(_user(), None, "rid")
    results = await uc.cleanup_deleted(ADMIN, None, "rid")
    assert [r.kb_id for r in results] == ["kb-a", "kb-b"]
    kb_repo.soft_delete.assert_not_awaited()
    assert [c.args[0] for c in collections.purge_collection.await_args_list] == [
        "kb-aaaaaaaa"
    ]
    assert kb_repo.find_deleted.await_args.kwargs.get("kb_ids") is None
    await uc.cleanup_deleted(ADMIN, ["kb-a"], "rid")
    assert kb_repo.find_deleted.await_args.kwargs["kb_ids"] == ["kb-a"]


async def test_c6_rerun_with_nothing_left_is_zero():
    uc, *_, collections = _make(
        docs=[], deleted=[_kb("kb-a", "kb-aaaaaaaa", status="deleted")]
    )
    collections.purge_collection.return_value = False  # 이미 없음 — 권한 행만 정리
    (r,) = await uc.cleanup_deleted(ADMIN, None, "rid")
    assert r.documents_deleted == 0 and r.complete and not r.collection_deleted


async def test_c7_database_errors_propagate():
    uc, _, _, deleter, _ = _make(docs=[_doc("d1")])
    deleter.delete_checked.side_effect = OperationalError("x", {}, Exception("db"))
    with pytest.raises(OperationalError):
        await uc.delete_kb("kb-1", _user(), "rid")
