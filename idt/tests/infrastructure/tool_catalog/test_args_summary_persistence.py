"""args_summary 영속 — wizard-tool-dependencies Design §3.3 (T-11).

category·is_builtin 과 달리 args_summary 는 sync 소유값이다(관리자 지정값 아님).
INSERT·UPDATE 모두 최신 스키마 요약으로 갱신한다.
"""
from unittest.mock import MagicMock

import pytest

from tests.infrastructure.tool_catalog.test_tool_catalog_repository import (
    _make_entry,
    _make_repo,
)


@pytest.mark.asyncio
async def test_insert_persists_args_summary():
    repo, session = _make_repo()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result
    entry = _make_entry("mcp:srv:get_quote")
    entry.args_summary = "symbol — 6자리 종목코드 (필수)"
    await repo.upsert_by_tool_id(entry, "r")
    model = session.add.call_args[0][0]
    assert model.args_summary == "symbol — 6자리 종목코드 (필수)"


@pytest.mark.asyncio
async def test_update_branch_sets_args_summary():
    repo, session = _make_repo()
    existing = MagicMock()
    existing.requires_env = None
    calls = []

    async def execute(stmt):
        calls.append(stmt)
        r = MagicMock()
        r.scalar_one_or_none.return_value = existing if len(calls) == 1 else None
        return r

    session.execute = execute
    entry = _make_entry("mcp:srv:get_quote")
    entry.args_summary = "symbol — 코드"
    await repo.upsert_by_tool_id(entry, "r")
    params = calls[1].compile().params
    assert params["args_summary"] == "symbol — 코드"
    assert "category" not in params  # 관리자 값 보존 계약은 그대로


def test_to_domain_maps_args_summary():
    repo, _ = _make_repo()
    model = MagicMock()
    model.requires_env = None
    model.args_summary = "q — 검색어"
    assert repo._to_domain(model).args_summary == "q — 검색어"
