"""저널 · 원칙 저장소 (SQLite 실제 세션) — UNIQUE
· 합치기 · 선택 · 켜고 끄기 · 진입 되돌리기."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.domain.market_analysis.account import DecisionDraft
from src.domain.market_analysis.principle import JournalDraft, PrincipleCandidate
from src.infrastructure.market_analysis.account_repository import DecisionRepository
from src.infrastructure.market_analysis.journal_repository import (
    JournalRepository,
    PrincipleRepository,
)
from src.infrastructure.market_analysis.models import (
    MaDecisionModel,
    MaJournalModel,
    MaPositionModel,
    MaPrincipleModel,
)
from src.infrastructure.persistence.models.base import Base

D = Decimal
NOW = datetime(2026, 11, 26, 6, 40)


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    tables = [
        MaPositionModel.__table__,
        MaDecisionModel.__table__,
        MaJournalModel.__table__,
        MaPrincipleModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


async def _position(factory, status="closed") -> int:
    async with factory() as s, s.begin():
        row = MaPositionModel(
            symbol="000660",
            name="SK하이닉스",
            status=status,
            slot_weight=D("1"),
            entry_price=D("10000"),
            entry_at=datetime(2026, 11, 20, 1),
            target_price=D("12000"),
            stop_loss=D("9500"),
            exit_price=D("9400"),
            exit_at=NOW,
            exit_reason="stop",
            profit_rate=D("-6.0000"),
            holding_days=6,
            created_at=NOW,
            updated_at=NOW,
        )
        s.add(row)
        await s.flush()
        return int(row.id)


def _draft(pid, **kw):
    base = dict(
        position_id=pid,
        one_line="한 줄",
        situation="s",
        evaluation="e",
        lessons=("l",),
        tags=("gap",),
        raw_answer=None,
        run_id="run-1",
        created_at=NOW,
    )
    base.update(kw)
    return JournalDraft(**base)


def _cand(
    condition="갭 상승 다음 날",
    action="진입하지 않는다",
    scope="buy",
    priority="high",
    confidence=3,
):
    return PrincipleCandidate(condition, action, "근거", scope, priority, confidence)


async def test_closed_position_decisions_and_unique_journal(factory):
    pid = await _position(factory)
    decisions = DecisionRepository(factory, MagicMock())
    for kind, decision, at in (
        ("sell", "sell", NOW),
        ("buy", "enter", datetime(2026, 11, 20)),
    ):
        await decisions.add(
            DecisionDraft(
                kind=kind,
                symbol="000660",
                name=None,
                decision=decision,
                created_at=at,
                position_id=pid,
                rationale=f"{kind} 근거",
            ),
            "r",
        )
    repo = JournalRepository(factory, MagicMock())
    pos = await repo.closed_position(pid, "r")
    assert (pos.exit_price, pos.exit_reason, pos.holding_days) == (D("9400"), "stop", 6)
    history = await repo.decisions_for(pid, "r")
    assert [d.kind for d in history] == ["buy", "sell"]  # 오래된 순

    assert await repo.has_journal(pid, "r") is False
    jid = await repo.save_journal(_draft(pid), "r")
    assert jid is not None and await repo.has_journal(pid, "r") is True
    assert await repo.save_journal(_draft(pid, one_line="두 번째"), "r") is None

    open_pid = await _position(factory, status="open")
    assert await repo.closed_position(open_pid, "r") is None


async def test_candidates_merge_inactive_by_default_and_selection(factory):
    repo = PrincipleRepository(factory, MagicMock())
    ids = await repo.add_candidates(
        journal_id=1,
        candidates=[_cand(), _cand(condition="RSI 80", scope="sell")],
        auto_activate=False,
        request_id="r",
    )
    assert len(ids) == 2
    assert await repo.active(scope="buy", limit=10, request_id="r") == []  # U12 · DD9

    again = await repo.add_candidates(
        journal_id=2,
        candidates=[
            _cand(condition=" 갭 상승  다음 날", action="진입하지 않는다", confidence=7)
        ],
        auto_activate=True,
        request_id="r",
    )
    assert again == [ids[0]]  # 같은 원칙 → 새 행 없음
    async with factory() as s:
        rows = (
            (await s.execute(select(MaPrincipleModel).order_by(MaPrincipleModel.id)))
            .scalars()
            .all()
        )
    assert len(rows) == 2
    assert (rows[0].supporting_count, rows[0].confidence, rows[0].is_active) == (
        2,
        7,
        False,
    )

    assert (
        await repo.set_active(
            principle_id=ids[0],
            is_active=True,
            priority="medium",
            updated_by="3",
            request_id="r",
        )
        is True
    )
    assert (
        await repo.set_active(
            principle_id=999,
            is_active=True,
            priority=None,
            updated_by="3",
            request_id="r",
        )
        is False
    )
    (p,) = await repo.active(scope="buy", limit=10, request_id="r")
    assert p.id == ids[0] and "갭 상승 다음 날 → 진입하지 않는다" in p.text
    assert "근거 거래 2건" in p.text
    assert await repo.active(scope="sell", limit=10, request_id="r") == []


async def test_auto_activate_true_creates_active(factory):
    repo = PrincipleRepository(factory, MagicMock())
    await repo.add_candidates(
        journal_id=1,
        candidates=[_cand(scope="all")],
        auto_activate=True,
        request_id="r",
    )
    assert len(await repo.active(scope="sell", limit=10, request_id="r")) == 1


async def test_mark_entry_failed_only_reverts_enter(factory):
    decisions = DecisionRepository(factory, MagicMock())
    did = await decisions.add(
        DecisionDraft(
            kind="buy", symbol="A", name=None, decision="enter", created_at=NOW
        ),
        "r",
    )
    await decisions.mark_entry_failed(
        decision_id=did, reason="ENTRY_FAILED: x", request_id="r"
    )
    async with factory() as s:
        row = await s.get(MaDecisionModel, did)
    assert (row.decision, row.skip_reason) == ("skip", "ENTRY_FAILED: x")


# ── ma-journal-recall §3.2 — 판단용 저널 후보 ──


async def _closed(factory, symbol, exit_at, *, sector=None, regime=None):
    async with factory() as s, s.begin():
        decision_id = None
        if regime is not None:
            d = MaDecisionModel(
                kind="buy",
                symbol=symbol,
                decision="enter",
                created_at=exit_at - timedelta(days=2),
                regime=regime,
            )
            s.add(d)
            await s.flush()
            decision_id = int(d.id)
        p = MaPositionModel(
            symbol=symbol,
            name=f"종목{symbol}",
            sector=sector,
            status="closed",
            slot_weight=D("1"),
            entry_price=D("10000"),
            entry_at=exit_at - timedelta(days=2),
            target_price=D("12000"),
            stop_loss=D("9500"),
            exit_price=D("9058"),
            exit_at=exit_at,
            exit_reason="stop",
            profit_rate=D("-9.4200"),
            holding_days=2,
            buy_decision_id=decision_id,
            created_at=exit_at,
            updated_at=exit_at,
        )
        s.add(p)
        await s.flush()
        return int(p.id)


async def test_recall_cases_join_order_and_limit(factory):
    repo = JournalRepository(factory, MagicMock())
    old = await _closed(factory, "005930", datetime(2026, 11, 20), regime="neutral")
    new = await _closed(
        factory,
        "060560",
        datetime(2026, 11, 26, 11),
        sector="유통",
        regime="strong_bear",
    )
    none = await _closed(factory, "000660", datetime(2026, 11, 25))  # 매수 판단 없음
    three = ["교훈1", "교훈2", "교훈3"]
    for pid, lessons in ((old, ["a"]), (new, three), (none, None)):
        await repo.save_journal(
            _draft(pid, one_line=f"요약{pid}", lessons=tuple(lessons or ())), "r"
        )
    await _position(factory, status="open")  # 저널 없음 — 나오지 않음

    got = await repo.recall_cases(limit=50, request_id="r")
    assert [c.symbol for c in got] == ["060560", "000660", "005930"]  # 최근 청산 순
    first = got[0]
    assert (first.sector, first.entry_regime, first.exit_reason) == (
        "유통",
        "strong_bear",
        "stop",
    )
    assert first.profit_rate == D("-9.4200") and first.holding_days == 2
    assert first.lessons == ("교훈1", "교훈2", "교훈3")
    assert got[1].entry_regime is None and got[1].lessons == ()
    assert len(await repo.recall_cases(limit=2, request_id="r")) == 2


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ("한 줄 문자열", ()),
        ({"a": "b"}, ()),
        (["교훈", 3, None, "둘째"], ("교훈", "둘째")),
    ],
)
async def test_recall_cases_keep_only_string_lessons(factory, stored, expected):
    """Analysis G-2 — lessons 가 리스트가 아니면 비우고, 리스트면 문자열만."""
    repo = JournalRepository(factory, MagicMock())
    pid = await _closed(factory, "060560", datetime(2026, 11, 26))
    async with factory() as s, s.begin():
        s.add(
            MaJournalModel(
                position_id=pid, one_line="요약", lessons=stored, created_at=NOW
            )
        )
    (case,) = await repo.recall_cases(limit=5, request_id="r")
    assert case.lessons == expected
