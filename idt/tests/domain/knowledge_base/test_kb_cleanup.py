"""kb-delete-cleanup Design §3.1 — 정리 결과·자동 컬렉션 삭제 판정 (C1)."""

from src.domain.knowledge_base.cleanup import (
    KbPurgeFailure,
    KbPurgeResult,
    collection_removable,
)


def test_c1_only_unshared_auto_collections_are_removable():
    assert collection_removable("kb-0b838911", other_active_users=0) is True
    assert collection_removable("kb-0b838911", other_active_users=1) is False
    assert collection_removable("wiki_knowledge", other_active_users=0) is False
    assert collection_removable("", other_active_users=0) is False


def test_c1_result_complete_only_without_failures():
    ok = KbPurgeResult("kb-1", 2, 10, 10, (), True, True)
    assert ok.complete is True
    bad = KbPurgeResult(
        "kb-1", 1, 5, 5, (KbPurgeFailure("doc-2", "busy"),), False, False
    )
    assert bad.complete is False
    assert bad.failed[0].reason == "busy"
