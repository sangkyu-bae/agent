"""KnowledgeBaseUseCase.update_scope (kb-scope-publish-sync design §2.2, T-4~8)."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from src.application.knowledge_base.use_case import KnowledgeBaseUseCase
from src.domain.auth.entities import User, UserRole, UserStatus
from src.domain.collection.permission_schemas import CollectionScope
from src.domain.department.entity import UserDepartment
from src.domain.knowledge_base.entities import KnowledgeBase
from src.domain.knowledge_base.errors import KbScopeNarrowingBlockedError
from src.domain.knowledge_base.interfaces import KbAgentRef
from src.domain.knowledge_base.policy import KnowledgeBasePolicy

PERSONAL = CollectionScope.PERSONAL
DEPARTMENT = CollectionScope.DEPARTMENT
PUBLIC = CollectionScope.PUBLIC


def _user(user_id: int = 1, role: UserRole = UserRole.USER) -> User:
    return User(
        email="u@t.com",
        password_hash="h",
        role=role,
        status=UserStatus.APPROVED,
        id=user_id,
    )


def _kb(scope=PERSONAL, collection="kb-12345678", owner_id=1, dept=None):
    return KnowledgeBase(
        id="kb-1",
        name="규정집",
        owner_id=owner_id,
        scope=scope,
        department_id=dept,
        collection_name=collection,
    )


def _dept(dept_id: str) -> UserDepartment:
    return UserDepartment(
        user_id=1,
        department_id=dept_id,
        is_primary=True,
        created_at=datetime(2026, 1, 1),
    )


def _build(kb: KnowledgeBase, *, agents=(), depts=("d1",)):
    kb_repo = AsyncMock()
    state = {"kb": kb}

    async def find_by_id(kb_id, request_id):
        return state["kb"]

    async def update_scope(kb_id, scope, department_id, request_id):
        state["kb"] = KnowledgeBase(
            **{**state["kb"].__dict__, "scope": scope, "department_id": department_id}
        )

    kb_repo.find_by_id.side_effect = find_by_id
    kb_repo.update_scope.side_effect = update_scope
    dept_repo = AsyncMock()
    dept_repo.find_departments_by_user.return_value = [_dept(d) for d in depts]
    reader = AsyncMock()
    reader.find_agents_using_kb.return_value = list(agents)
    perm_repo = AsyncMock()
    perm_repo.find_by_collection_name.return_value = MagicMock()
    logger = MagicMock()
    uc = KnowledgeBaseUseCase(
        kb_repo=kb_repo,
        policy=KnowledgeBasePolicy(),
        assigner=AsyncMock(),
        dept_repo=dept_repo,
        logger=logger,
        usage_reader=reader,
        perm_repo=perm_repo,
    )
    return uc, kb_repo, reader, perm_repo, logger


async def test_t4_widen_updates_kb_and_auto_collection_permission():
    uc, kb_repo, reader, perm_repo, logger = _build(_kb())
    kb = await uc.update_scope("kb-1", _user(), DEPARTMENT, "d1", "r")
    assert (kb.scope, kb.department_id) == (DEPARTMENT, "d1")
    kb_repo.update_scope.assert_awaited_once_with("kb-1", DEPARTMENT, "d1", "r")
    perm_repo.update_scope.assert_awaited_once_with(
        "kb-12345678", DEPARTMENT, "d1", "r"
    )
    reader.find_agents_using_kb.assert_not_awaited()  # 넓히기는 조회 안 함
    logger.info.assert_any_call(
        "KnowledgeBase scope changed",
        request_id="r",
        kb_id="kb-1",
        before="PERSONAL",
        after="DEPARTMENT",
        department_id="d1",
        collection_synced=True,
    )


async def test_t4_shared_collection_permission_is_untouched():
    uc, kb_repo, _, perm_repo, _ = _build(_kb(collection="shared-col"))
    await uc.update_scope("kb-1", _user(), PUBLIC, None, "r")
    kb_repo.update_scope.assert_awaited_once_with("kb-1", PUBLIC, None, "r")
    perm_repo.update_scope.assert_not_awaited()


async def test_auto_collection_without_permission_row_updates_kb_only():
    uc, kb_repo, _, perm_repo, logger = _build(_kb())
    perm_repo.find_by_collection_name.return_value = None
    await uc.update_scope("kb-1", _user(), PUBLIC, None, "r")
    kb_repo.update_scope.assert_awaited_once()
    perm_repo.update_scope.assert_not_awaited()
    logger.warning.assert_called_once()


async def test_t5_narrowing_blocked_by_wider_agent():
    agents = [
        KbAgentRef("a1", "부서봇", "department", "1"),
        KbAgentRef("a2", "개인봇", "private", "1"),
    ]
    uc, kb_repo, _, perm_repo, _ = _build(_kb(scope=PUBLIC), agents=agents)
    with pytest.raises(KbScopeNarrowingBlockedError) as exc:
        await uc.update_scope("kb-1", _user(), PERSONAL, None, "r")
    assert [a.agent_id for a in exc.value.agents] == ["a1"]
    kb_repo.update_scope.assert_not_awaited()
    perm_repo.update_scope.assert_not_awaited()


async def test_t6_narrowing_allowed_when_agents_fit():
    agents = [KbAgentRef("a1", "부서봇", "department", "1")]
    uc, kb_repo, reader, _, _ = _build(_kb(scope=PUBLIC), agents=agents)
    kb = await uc.update_scope("kb-1", _user(), DEPARTMENT, "d1", "r")
    assert kb.scope == DEPARTMENT
    reader.find_agents_using_kb.assert_awaited_once_with("kb-1", "r")


async def test_t7_other_user_is_forbidden():
    uc, kb_repo, _, _, _ = _build(_kb(owner_id=1))
    with pytest.raises(PermissionError):
        await uc.update_scope("kb-1", _user(user_id=2), PUBLIC, None, "r")
    kb_repo.update_scope.assert_not_awaited()


async def test_t7_admin_may_change():
    uc, kb_repo, _, _, _ = _build(_kb(owner_id=1), depts=())
    await uc.update_scope(
        "kb-1", _user(user_id=9, role=UserRole.ADMIN), PUBLIC, None, "r"
    )
    kb_repo.update_scope.assert_awaited_once()


async def test_t7_same_scope_is_a_no_op():
    uc, kb_repo, _, perm_repo, _ = _build(_kb(scope=DEPARTMENT, dept="d1"))
    kb = await uc.update_scope("kb-1", _user(), DEPARTMENT, "d1", "r")
    assert kb.scope == DEPARTMENT
    kb_repo.update_scope.assert_not_awaited()
    perm_repo.update_scope.assert_not_awaited()


async def test_department_must_be_users_own():
    uc, kb_repo, _, _, _ = _build(_kb(), depts=("d1",))
    with pytest.raises(ValueError, match="don't belong"):
        await uc.update_scope("kb-1", _user(), DEPARTMENT, "d2", "r")
    kb_repo.update_scope.assert_not_awaited()


async def test_missing_kb_is_not_found():
    uc, kb_repo, _, _, _ = _build(_kb())
    kb_repo.find_by_id.side_effect = None
    kb_repo.find_by_id.return_value = None
    with pytest.raises(ValueError, match="not found"):
        await uc.update_scope("kb-x", _user(), PUBLIC, None, "r")


async def test_t8_permission_update_failure_propagates():
    uc, _, _, perm_repo, _ = _build(_kb())
    perm_repo.update_scope.side_effect = RuntimeError("db down")
    with pytest.raises(RuntimeError):
        await uc.update_scope("kb-1", _user(), PUBLIC, None, "r")


async def test_g2_narrowing_without_reader_fails_closed():
    """Analysis G-2 — 조회 포트가 없으면 좁히기를 판정 없이 허용하지 않는다."""
    uc, kb_repo, _, _, _ = _build(_kb(scope=PUBLIC))
    uc._usage_reader = None
    with pytest.raises(RuntimeError, match="usage reader"):
        await uc.update_scope("kb-1", _user(), PERSONAL, None, "r")
    kb_repo.update_scope.assert_not_awaited()


async def test_g6_same_department_is_a_no_op_even_without_membership():
    """Analysis G-6 — 같은 값이면 부서 검증 전에 그대로 돌려준다.

    소속이 빠진 사용자가 같은 부서 값을 다시 저장해도 422 가 아니다.
    """
    uc, kb_repo, _, _, _ = _build(_kb(scope=DEPARTMENT, dept="d1"), depts=())
    kb = await uc.update_scope("kb-1", _user(), DEPARTMENT, "d1", "r")
    assert kb.department_id == "d1"
    kb_repo.update_scope.assert_not_awaited()
