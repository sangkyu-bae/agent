"""KB 범위 변경 규칙 (kb-scope-publish-sync design §3.1, §8.1 T-1~3)."""

from __future__ import annotations

import pytest
from src.domain.auth.entities import UserRole
from src.domain.collection.permission_schemas import CollectionScope
from src.domain.knowledge_base.entities import KnowledgeBase
from src.domain.knowledge_base.errors import (
    KbScopeNarrowingBlockedError,
    KbScopeTooNarrowError,
)
from src.domain.knowledge_base.interfaces import KbAgentRef
from src.domain.knowledge_base.policy import KnowledgeBasePolicy as P

PERSONAL = CollectionScope.PERSONAL
DEPARTMENT = CollectionScope.DEPARTMENT
PUBLIC = CollectionScope.PUBLIC


def _kb(owner_id: int = 1) -> KnowledgeBase:
    return KnowledgeBase(
        id="kb-1",
        name="규정집",
        owner_id=owner_id,
        scope=PERSONAL,
        collection_name="kb-12345678",
    )


def _agent(visibility: str, agent_id: str = "a1") -> KbAgentRef:
    return KbAgentRef(
        agent_id=agent_id,
        name=f"에이전트{agent_id}",
        visibility=visibility,
        user_id="1",
    )


class TestValidateScopeChange:
    def test_department_requires_department_id(self):
        with pytest.raises(ValueError, match="department_id is required"):
            P.validate_scope_change(DEPARTMENT, None, ["d1"])

    def test_department_must_be_users_own(self):
        with pytest.raises(ValueError, match="don't belong"):
            P.validate_scope_change(DEPARTMENT, "d2", ["d1"])

    def test_department_returns_department_id(self):
        assert P.validate_scope_change(DEPARTMENT, "d1", ["d1"]) == "d1"

    @pytest.mark.parametrize("scope", [PERSONAL, PUBLIC])
    def test_non_department_clears_department_id(self, scope):
        assert P.validate_scope_change(scope, "d1", []) is None


class TestNarrowing:
    @pytest.mark.parametrize(
        ("old", "new", "expected"),
        [
            (PUBLIC, DEPARTMENT, True),
            (PUBLIC, PERSONAL, True),
            (DEPARTMENT, PERSONAL, True),
            (PERSONAL, DEPARTMENT, False),
            (DEPARTMENT, DEPARTMENT, False),  # 부서만 바뀌는 것은 좁히기 아님
            (PERSONAL, PUBLIC, False),
        ],
    )
    def test_is_narrowing_compares_rank(self, old, new, expected):
        assert P.is_narrowing(old, new) is expected

    def test_public_to_department_blocks_only_public_agents(self):
        agents = [
            _agent("public", "a1"),
            _agent("department", "a2"),
            _agent("private", "a3"),
        ]
        blockers = P.narrowing_blockers(DEPARTMENT, agents)
        assert [a.agent_id for a in blockers] == ["a1"]

    def test_to_personal_blocks_department_and_public(self):
        agents = [
            _agent("public", "a1"),
            _agent("department", "a2"),
            _agent("private", "a3"),
        ]
        blockers = P.narrowing_blockers(PERSONAL, agents)
        assert [a.agent_id for a in blockers] == ["a1", "a2"]

    def test_no_agents_no_blockers(self):
        assert P.narrowing_blockers(PERSONAL, []) == []


class TestCanManageSettingsRef:
    def test_owner(self):
        assert P.can_manage_settings_ref(1, UserRole.USER, _kb(owner_id=1))

    def test_admin(self):
        assert P.can_manage_settings_ref(9, UserRole.ADMIN, _kb(owner_id=1))

    def test_other_user(self):
        assert not P.can_manage_settings_ref(2, UserRole.USER, _kb(owner_id=1))

    def test_missing_user(self):
        assert not P.can_manage_settings_ref(None, UserRole.USER, _kb())


class TestRequiredScope:
    @pytest.mark.parametrize(
        ("visibility", "scope"),
        [("private", PERSONAL), ("department", DEPARTMENT), ("public", PUBLIC)],
    )
    def test_scope_for_visibility(self, visibility, scope):
        assert P.scope_for_visibility(visibility) == scope


class TestErrors:
    def test_too_narrow_is_a_value_error_with_original_message(self):
        e = KbScopeTooNarrowError(
            "원래 문구",
            requested="department",
            max_visibility="private",
            required_scope="DEPARTMENT",
            target_department_id="d1",
            kbs=[
                {
                    "kb_id": "kb-1",
                    "name": "규정집",
                    "scope": "PERSONAL",
                    "can_change": True,
                }
            ],
        )
        assert isinstance(e, ValueError) and str(e) == "원래 문구"
        assert e.kbs[0]["can_change"] is True and e.required_scope == "DEPARTMENT"

    def test_narrowing_blocked_keeps_agents(self):
        e = KbScopeNarrowingBlockedError("kb-1", [_agent("public")])
        assert e.kb_id == "kb-1" and e.agents[0].visibility == "public"
