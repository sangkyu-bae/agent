"""매수 판단 사후 성과 저장소 — 대상 조회 · 결과 저장 · 실행 선점.

Design Ref: ma-outcome-tracking §3.3, §3.4
- 동시 실행은 active_key, 하루 한 번은 auto_date 의 UNIQUE 로 막는다.
- 종료 처리는 running 인 행만 바꾼다 — 회수된 실행이 늦게 끝나도 새 선점은 그대로다.
- application 을 import 하지 않는다 (값 타입은 domain).

Design Ref: ma-level-fill-outcome §3.5 — 채움 값은 판단 당시 기록이 먼저고, 없으면
저장된 소급 값이다. 소급분은 끝난 판단이어도 채움 측정 전이면 한 번 더 대상이 된다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.level_fill import (
    FillLevels,
    FillSource,
    fill_from_record,
)
from src.domain.market_analysis.outcome import (
    HORIZONS,
    HorizonResult,
    HorizonState,
    OutcomeStatus,
    Reach,
    Subject,
)
from src.domain.market_analysis.outcome_run import (
    OutcomeDraft,
    RunResult,
    RunStatus,
    RunTrigger,
    TrackTarget,
)
from src.domain.market_analysis.outcome_stats import OutcomeRow, outcome_view
from src.infrastructure.market_analysis.models import (
    MaDecisionModel,
    MaDecisionOutcomeModel,
    MaOutcomeRunModel,
    MaReportModel,
)

ACTIVE = "active"


class OutcomeRepository:
    def __init__(
        self, session_factory: Callable[[], Any], logger: LoggerInterface
    ) -> None:
        self._sf = session_factory
        self._logger = logger

    # ── 실행 선점 ───────────────────────────────────────────────────────────

    async def try_start(
        self,
        *,
        trigger: RunTrigger,
        auto_date: date | None,
        now: datetime,
        stale_before: datetime,
        request_id: str,
    ) -> int | None:
        await self._release_stale(now, stale_before, request_id)
        row = MaOutcomeRunModel(
            run_trigger=trigger.value,
            auto_date=auto_date,
            active_key=ACTIVE,
            status=RunStatus.RUNNING.value,
            targets=0,
            saved=0,
            started_at=now,
        )
        try:
            async with self._sf() as session, session.begin():
                session.add(row)
                await session.flush()
                return int(row.id)
        except IntegrityError:
            return None

    async def _release_stale(
        self, now: datetime, stale_before: datetime, request_id: str
    ) -> None:
        stmt = (
            update(MaOutcomeRunModel)
            .where(
                MaOutcomeRunModel.status == RunStatus.RUNNING.value,
                MaOutcomeRunModel.started_at < stale_before,
            )
            .values(
                status=RunStatus.ABANDONED.value,
                active_key=None,
                auto_date=None,
                finished_at=now,
            )
        )
        async with self._sf() as session, session.begin():
            count = (await session.execute(stmt)).rowcount
        if count:
            self._logger.warning(
                "market_analysis abandoned stale outcome run",
                request_id=request_id,
                count=count,
            )

    async def has_auto(
        self, day: date, stale_before: datetime, request_id: str
    ) -> bool:
        """그날 자동 실행이 있었는가 — 주인이 사라진 running 은 없는 것으로 본다."""
        stmt = select(MaOutcomeRunModel.id).where(
            MaOutcomeRunModel.auto_date == day,
            or_(
                MaOutcomeRunModel.status != RunStatus.RUNNING.value,
                MaOutcomeRunModel.started_at >= stale_before,
            ),
        )
        async with self._sf() as session:
            return (await session.execute(stmt.limit(1))).first() is not None

    async def finish(
        self, *, run_id: int, result: RunResult, now: datetime, request_id: str
    ) -> bool:
        values: dict[str, Any] = {
            "status": result.status.value,
            "active_key": None,
            "last_day": result.last_day,
            "targets": result.targets,
            "saved": result.saved,
            "failures": result.failures,
            "error": result.error,
            "finished_at": now,
        }
        if result.status is RunStatus.ABANDONED:
            values["auto_date"] = None  # 그날 다시 시작할 수 있게
        stmt = (
            update(MaOutcomeRunModel)
            .where(
                MaOutcomeRunModel.id == run_id,
                MaOutcomeRunModel.status == RunStatus.RUNNING.value,
            )
            .values(**values)
        )
        async with self._sf() as session, session.begin():
            return bool((await session.execute(stmt)).rowcount)

    # ── 대상 · 결과 ─────────────────────────────────────────────────────────

    async def targets(self, request_id: str) -> list[TrackTarget]:
        """판단가가 있는 매수 판단 중 아직 끝나지 않은 것 (Plan FR-07)."""
        d, o = MaDecisionModel, MaDecisionOutcomeModel
        unmeasured_backfill = and_(
            o.status == OutcomeStatus.DONE.value,
            o.fill_source == FillSource.BACKFILL.value,
            o.fill_last_day.is_(None),
        )
        stmt = (
            select(*_TARGET_COLUMNS)
            .outerjoin(o, o.decision_id == d.id)
            .outerjoin(MaReportModel, MaReportModel.id == d.report_id)
            .where(
                d.kind == "buy",
                d.price_at_decision > 0,
                or_(
                    o.decision_id.is_(None),
                    o.status == OutcomeStatus.TRACKING.value,
                    unmeasured_backfill,
                ),
            )
            .order_by(d.id)
        )
        async with self._sf() as session:
            rows = (await session.execute(stmt)).all()
        return [_target(r) for r in rows]

    async def save(
        self, drafts: list[OutcomeDraft], now: datetime, request_id: str
    ) -> int:
        async with self._sf() as session, session.begin():
            for draft in drafts:
                row = await session.get(MaDecisionOutcomeModel, draft.decision_id)
                if row is None:
                    row = MaDecisionOutcomeModel(
                        decision_id=draft.decision_id, created_at=now
                    )
                    session.add(row)
                for key, value in _values(draft, row, now).items():
                    setattr(row, key, value)
        return len(drafts)

    # ── 조회 (§4.2 · §4.4) ──────────────────────────────────────────────────

    async def outcome_rows(
        self, *, since: datetime | None, include_provisional: bool, request_id: str
    ) -> list[OutcomeRow]:
        """매수 판단 + 결과 (오래된 순). 결과가 없는 판단도 건수에 잡히게 돌려준다."""
        d, o = MaDecisionModel, MaDecisionOutcomeModel
        stmt = (
            select(d, MaReportModel.signals, o)
            .outerjoin(o, o.decision_id == d.id)
            .outerjoin(MaReportModel, MaReportModel.id == d.report_id)
            .where(d.kind == "buy")
            .order_by(d.created_at, d.id)
        )
        if since is not None:
            stmt = stmt.where(d.created_at >= since)
        if not include_provisional:
            stmt = stmt.where(d.provisional.is_(False))
        async with self._sf() as session:
            rows = (await session.execute(stmt)).all()
        return [_outcome_row(*r) for r in rows]

    async def outcome_views(
        self, decision_ids: Sequence[int], request_id: str
    ) -> dict[int, dict[str, Any]]:
        if not decision_ids:
            return {}
        o = MaDecisionOutcomeModel
        stmt = select(o).where(o.decision_id.in_(list(decision_ids)))
        async with self._sf() as session:
            rows = (await session.execute(stmt)).scalars().all()
        return {
            int(r.decision_id): outcome_view(
                status=r.status,
                base_date=r.base_date,
                factor=Decimal(str(r.adjust_factor)),
                horizons=_horizons(r),
                reach=None if r.reach is None else Reach(r.reach),
            )
            for r in rows
        }

    async def run_state(
        self, stale_before: datetime, request_id: str
    ) -> dict[str, Any]:
        """실행 중 여부와 끝난 실행 중 가장 최근 것 (다른 서버의 실행도 보인다).

        as_of 는 저장된 결과가 반영한 가장 최근 거래일이다 — 마지막 실행이
        실패로 끝나도 화면의 기준일이 사라지지 않는다."""
        m = MaOutcomeRunModel
        alive = select(m.id).where(
            m.status == RunStatus.RUNNING.value, m.started_at >= stale_before
        )
        done = (
            select(m)
            .where(m.status != RunStatus.RUNNING.value)
            .order_by(m.id.desc())
            .limit(1)
        )
        async with self._sf() as session:
            running = (await session.execute(alive.limit(1))).first() is not None
            last = (await session.execute(done)).scalars().first()
            as_of = (
                await session.execute(select(func.max(MaDecisionOutcomeModel.last_day)))
            ).scalar()
        return {
            "running": running,
            "last": None if last is None else _run(last),
            "as_of": None if as_of is None else as_of.isoformat(),
        }


def _horizons(o: MaDecisionOutcomeModel) -> dict[int, HorizonResult]:
    out = {}
    for h in HORIZONS:
        state = getattr(o, f"state_{h}")
        out[h] = HorizonResult(
            None if state is None else HorizonState(state),
            *(_dec(getattr(o, f"{k}_{h}")) for k in ("ret", "excess", "high", "low")),
        )
    return out


def _outcome_row(
    d: MaDecisionModel, signals: Any, o: MaDecisionOutcomeModel | None
) -> OutcomeRow:
    price = _dec(d.price_at_decision)
    rules = signals if isinstance(signals, list) else []
    return OutcomeRow(
        decision_id=int(d.id),
        symbol=d.symbol,
        name=d.name,
        created_at=d.created_at,
        price=price if price is not None and price > 0 else None,
        target=_dec(d.target_price),
        stop=_dec(d.stop_loss),
        decision=d.decision,
        score=d.score,
        regime=d.regime,
        gate=d.gate if isinstance(d.gate, dict) else None,
        signals=tuple(
            str(s["rule"]) for s in rules if isinstance(s, dict) and s.get("rule")
        ),
        status=None if o is None else o.status,
        base_date=None if o is None else o.base_date,
        horizons={} if o is None else _horizons(o),
        reach=None if o is None or o.reach is None else Reach(o.reach),
        fill=_fill(d.gate, o),
        fill_reach=(None if o is None or o.fill_reach is None else Reach(o.fill_reach)),
    )


def _run(r: MaOutcomeRunModel) -> dict[str, Any]:
    done = r.finished_at
    return {
        "status": r.status,
        "trigger": r.run_trigger,
        "last_day": None if r.last_day is None else r.last_day.isoformat(),
        "targets": int(r.targets),
        "saved": int(r.saved),
        "failed": len(r.failures or []),
        "error": r.error,
        "finished_at": None if done is None else done.replace(tzinfo=UTC).isoformat(),
    }


# targets() 가 읽는 열 — _target 이 이름으로 꺼낸다.
_TARGET_COLUMNS = (
    MaDecisionModel.id,
    MaDecisionModel.symbol,
    MaDecisionModel.created_at,
    MaDecisionModel.price_at_decision,
    MaDecisionModel.target_price,
    MaDecisionModel.stop_loss,
    MaDecisionModel.gate,
    MaReportModel.header_facts,
    MaDecisionOutcomeModel.board,
    MaDecisionOutcomeModel.base_date,
    MaDecisionOutcomeModel.raw_close,
    MaDecisionOutcomeModel.last_day,
    MaDecisionOutcomeModel.fill_target,
    MaDecisionOutcomeModel.fill_stop,
    MaDecisionOutcomeModel.fill_source,
    MaDecisionOutcomeModel.fill_price_ok,
    MaDecisionOutcomeModel.fill_last_day,
)


def _target(r: Any) -> TrackTarget:
    return TrackTarget(
        subject=Subject(
            decision_id=int(r.id),
            symbol=r.symbol,
            decided_at=r.created_at,
            price=Decimal(str(r.price_at_decision)),
            target=_dec(r.target_price),
            stop=_dec(r.stop_loss),
        ),
        board=r.board or _report_board(r.header_facts),
        base_date=r.base_date,
        raw_close=_dec(r.raw_close),
        last_day=r.last_day,
        fill=_fill(r.gate, r),
        fill_last_day=r.fill_last_day,
    )


def _fill(gate: Any, stored: Any) -> FillLevels | None:
    """판단 당시 기록이 먼저다. 없으면 저장된 소급 값 (stored 는 fill_* 를 가진 행)."""
    record = gate.get("level_candidates") if isinstance(gate, dict) else None
    found = fill_from_record(record)
    if found is not None or stored is None:
        return found
    if stored.fill_source != FillSource.BACKFILL.value:
        return None
    target, stop = _dec(stored.fill_target), _dec(stored.fill_stop)
    if target is None and stop is None:
        return None
    ok = stored.fill_price_ok
    return FillLevels(
        target, stop, None if ok is None else bool(ok), FillSource.BACKFILL
    )


def _report_board(header: Any) -> str | None:
    sector = header.get("sector") if isinstance(header, dict) else None
    return (sector.get("board") or None) if isinstance(sector, dict) else None


def _dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _values(
    draft: OutcomeDraft, row: MaDecisionOutcomeModel, now: datetime
) -> dict[str, Any]:
    outcome = draft.outcome
    values: dict[str, Any] = {
        "symbol": draft.symbol,
        "base_date": outcome.base_date,
        "base_price": draft.base_price,
        "board": draft.board or row.board,
        # 첫 측정 때 고정 — 나중 조회의 값으로 바꾸면 보정 비율이 틀어진다 (§3.5)
        "raw_close": draft.raw_close if row.raw_close is None else row.raw_close,
        "adjust_factor": outcome.factor,
        "last_day": draft.last_day,
        "reach": None if outcome.reach is None else outcome.reach.value,
        "reach_date": outcome.reach_date,
        "status": draft.status.value,
        "status_reason": draft.status_reason,
        "updated_at": now,
        **_fill_values(draft),
    }
    for h, r in ((h, outcome.horizons.get(h)) for h in HORIZONS):
        if r is None:
            continue
        values[f"state_{h}"] = None if r.state is None else r.state.value
        values[f"ret_{h}"], values[f"excess_{h}"] = r.ret, r.excess
        values[f"high_{h}"], values[f"low_{h}"] = r.high, r.low
    return values


def _fill_values(draft: OutcomeDraft) -> dict[str, Any]:
    """채움 열 (ma-level-fill-outcome §3.5). 채움이 없어도 측정한 날은 남긴다."""
    fill, outcome = draft.fill, draft.outcome
    reach = outcome.fill_reach
    return {
        "fill_target": None if fill is None else fill.target,
        "fill_stop": None if fill is None else fill.stop,
        "fill_source": None if fill is None else fill.source.value,
        "fill_price_ok": None if fill is None else fill.price_ok,
        "fill_reach": None if reach is None else reach.value,
        "fill_reach_date": outcome.fill_reach_date,
        "fill_last_day": draft.last_day,
    }
