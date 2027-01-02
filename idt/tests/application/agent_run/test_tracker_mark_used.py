"""채택 기록 — 실제 SQL 로 tracker·저장소·근거 정책을 함께 확인한다 (T11·T13)."""

from unittest.mock import MagicMock

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from src.application.agent_run.tracker import RunTracker
from src.domain.agent_run.source_policy import (
    WEB_COLLECTION,
    RunEvidence,
    RunSourcePolicy,
)
from src.domain.agent_run.value_objects import RunId
from src.infrastructure.persistence.models.agent_run import RetrievalSourceModel
from src.infrastructure.persistence.repositories.agent_run_repository import (
    SqlAlchemyAgentRunRepository,
)

RUN = RunId("11111111-1111-1111-1111-111111111111")
OTHER = RunId("22222222-2222-2222-2222-222222222222")
A, B, C = (f"https://e.example/{x}" for x in "abc")
SEEN = [A, B, C]


@pytest.fixture
async def env(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(RetrievalSourceModel.__table__.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    logger = MagicMock()
    tracker = RunTracker(
        session_factory=factory, cost_calculator=MagicMock(),
        model_name_resolver=MagicMock(), logger=logger,
    )
    yield tracker, factory, logger
    await engine.dispose()


async def _record(tracker, *urls, run=RUN, collection=WEB_COLLECTION):
    for rank, url in enumerate(urls, 1):
        await tracker.record_retrieval(
            run_id=run, tool_call_id=None, collection_name=collection,
            document_id=url[:150], rank_index=rank,
            metadata={"title": url, "url_full": url},
        )


async def _rows(factory, run=RUN):
    async with factory() as session:
        return await SqlAlchemyAgentRunRepository(session).find_retrievals(run)


async def _used(factory, run=RUN):
    return {
        (r.collection_name, r.metadata_json["url_full"]): r.metadata_json.get("used")
        for r in await _rows(factory, run)
    }


async def test_marks_used_and_unused(env):
    tracker, factory, _ = env
    await _record(tracker, A, B)
    await _record(tracker, A, run=OTHER)
    await _record(tracker, C, collection="kb")
    assert await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, [A], SEEN) == 1
    assert await _used(factory) == {
        (WEB_COLLECTION, A): True, (WEB_COLLECTION, B): False, ("kb", C): None,
    }
    assert await _used(factory, OTHER) == {(WEB_COLLECTION, A): None}
    assert (await _rows(factory))[0].metadata_json["title"] == A


async def test_second_search_keeps_first_adoption(env):
    tracker, factory, _ = env
    await _record(tracker, A, B)
    await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, [A], SEEN)
    await _record(tracker, C)
    await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, [C], SEEN)
    used = {url: v for (_, url), v in (await _used(factory)).items()}
    assert used == {A: True, B: False, C: True}


async def test_mismatch_changes_nothing_and_warns(env):
    tracker, factory, logger = env
    await _record(tracker, A)
    assert await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, [B], SEEN) == 0
    assert await _used(factory) == {(WEB_COLLECTION, A): None}
    logger.warning.assert_called_once()


async def test_failure_is_absorbed(env):
    tracker, _, logger = env
    tracker._session_factory = MagicMock(side_effect=RuntimeError("db down"))
    assert await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, [A], SEEN) == 0
    logger.warning.assert_called_once()


async def test_source_list_reads_adoption_from_rows(env):
    """SC-4: 저장된 행에서 만든 근거 목록이 채택 여부를 그대로 따른다."""
    tracker, factory, _ = env
    await _record(tracker, A, B)
    await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, [B], SEEN)
    evidence = RunEvidence(
        retrievals=await _rows(factory), tool_calls=[], filenames={}, mcp_tools={},
    )
    items = RunSourcePolicy.build(evidence, max_items=10)
    assert [(i.url, i.used) for i in items] == [(B, True), (A, False)]


async def test_partial_match_is_logged(env):
    """일부 출처만 맞으면 나머지 행을 판단하지 못한 사실을 로그에 남긴다."""
    tracker, factory, logger = env
    await _record(tracker, A, B)
    assert (
        await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, [A, "한겨레"], SEEN)
        == 1
    )
    assert await _used(factory) == {
        (WEB_COLLECTION, A): True,
        (WEB_COLLECTION, B): None,
    }
    assert logger.warning.call_args.kwargs["undecided"] == 1


async def test_unknown_adoption_is_kept_by_later_search(env):
    """G3: 원문을 넘긴 1차 검색의 자료를 2차 검색이 미사용으로 바꾸지 않는다."""
    tracker, factory, logger = env
    await _record(tracker, A, B)
    assert await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, None, [A, B]) == 0
    logger.warning.assert_not_called()
    await _record(tracker, A, C)
    assert await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, [C], [A, C]) == 1
    used = [
        (r.metadata_json["url_full"], r.metadata_json["used"])
        for r in await _rows(factory)
    ]
    assert sorted(used, key=str) == sorted(
        [(A, None), (B, None), (A, False), (C, True)], key=str,
    )


async def test_rows_outside_this_search_are_untouched(env):
    """기록 없이 끝난 검색(폴백 경로 등)의 행은 판단하지 않는다."""
    tracker, factory, _ = env
    await _record(tracker, A)
    await _record(tracker, C)
    await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, [C], [C])
    assert await _used(factory) == {
        (WEB_COLLECTION, A): None,
        (WEB_COLLECTION, C): True,
    }


async def test_no_adoption_marks_all_unused(env):
    """G7: 근거를 하나도 채택하지 않은 검색의 자료는 답변 근거가 아니다."""
    tracker, factory, logger = env
    await _record(tracker, A, B)
    assert await tracker.mark_retrievals_used(RUN, WEB_COLLECTION, [], [A, B]) == 0
    assert set((await _used(factory)).values()) == {False}
    logger.warning.assert_not_called()
