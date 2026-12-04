"""회차 스케줄러 — 30초 틱 1회의 일 (ticker 가 부른다).

Design Ref: stock-analysis-agents §2.2, DD6, Plan FR-01 · SC-2.
1. 설정 시각이 지난 슬롯마다 회차 행을 선점한다
(DB UNIQUE — 다중 인스턴스·다음 틱에서 1회만)
2. 스위치 OFF → skipped(DISABLED) 를 남기고 LLM 을 부르지 않는다 (SC-2)
3. 주말 → skipped(WEEKEND), 다른 회차 실행 중 → skipped(BUSY)
4. 아니면 회차를 백그라운드 태스크로 실행한다 — 틱은 막히지 않는다
`recover()` 가 마지막 활동이 오래된 running 회차를 abandoned 로 회수한다 (§10, U11) —
기동 때와 주기적으로. 진행 중인 남의 회차는 건드리지 않는다(2026-11-30).
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from datetime import datetime

from src.application.market_analysis.bounded import StallBudget
from src.application.market_analysis.ports import RoundStore, SettingReader
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.round import (
    RoundRecoveryPolicy,
    RoundSchedulePolicy,
    SkipReason,
)
from src.domain.market_analysis.value_objects import RoundKind, RoundTrigger


class RoundScheduler:
    def __init__(
        self,
        *,
        settings: SettingReader,
        rounds: RoundStore,
        runner: object,
        logger: LoggerInterface,
        now_utc: Callable[[], datetime],
        budget: StallBudget | None = None,
    ) -> None:
        # ma-round-stall-guard §3.4 — 회차 전체 상한·유예
        self._budget = budget or StallBudget()
        self._watchers: set[asyncio.Task] = set()
        self._settings = settings
        self._rounds = rounds
        self._runner = runner
        self._logger = logger
        self._now_utc = now_utc
        self._task: asyncio.Task | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def recover(self, request_id: str) -> int:
        """마지막 활동이 오래된 running 회차만 회수한다 (RoundRecoveryPolicy).

        같은 DB 를 쓰는 다른 프로세스·인스턴스가 실행 중인 회차는 활동이 살아 있어
        건드리지 않는다. 기동 때와 주기적으로(ticker) 불린다.
        """
        now = self._now_utc()
        stale = [
            round_id
            for round_id, last in await self._rounds.running_activity(request_id)
            if RoundRecoveryPolicy.is_stale(last, now)
        ]
        if not stale:
            return 0
        count = await self._rounds.abandon_rounds(stale, request_id)
        if count:
            self._logger.warning(
                "market_analysis abandoned stale running rounds",
                request_id=request_id,
                count=count,
                round_ids=stale,
            )
        return count

    async def tick(self, request_id: str) -> list[tuple[str, str]]:
        setting = await self._settings.get(request_id)
        actions: list[tuple[str, str]] = []
        for due in RoundSchedulePolicy.due_slots(self._now_utc(), setting.round_times):
            round_id = await self._rounds.try_claim(
                trade_date=due.trade_date,
                slot=due.slot,
                kind=due.kind,
                trigger=RoundTrigger.AUTO,
                request_id=request_id,
            )
            if round_id is None:
                continue  # 이미 다른 틱·인스턴스가 처리했다
            reason = await self._skip_reason(
                setting.enabled, due.trade_date, round_id, request_id
            )
            if reason is not None:
                await self._rounds.skip(
                    round_id=round_id, reason=reason, request_id=request_id
                )
                actions.append((due.slot, f"skipped:{reason}"))
                continue
            self._start(round_id, due.trade_date, due.kind, setting, request_id)
            actions.append((due.slot, "started"))
        return actions

    async def run_now(self, kind: RoundKind | None, request_id: str) -> int | None:
        """수동 회차 (module-8 `POST /rounds/run-now`). 자동 스위치·주말과 무관하고
        상한·휴장 판정은 회차 실행기가 그대로 적용한다. 실행 중인 회차가 있거나
        같은 분에 이미 수동 회차가 있으면 None (호출자가 409).
        종류를 안 주면 자동 회차와 같은 규칙(서울 15:30 기준)으로 정한다."""
        if self.running or await self._rounds.any_running(
            exclude_id=None, request_id=request_id
        ):
            return None
        setting = await self._settings.get(request_id)
        now_kst = RoundSchedulePolicy.to_kst(self._now_utc())
        slot = now_kst.strftime("%H:%M")
        kind = kind or RoundSchedulePolicy.kind_for(slot)
        round_id = await self._rounds.try_claim(
            trade_date=now_kst.date(),
            slot=slot,
            kind=kind,
            trigger=RoundTrigger.MANUAL,
            request_id=request_id,
        )
        if round_id is None:
            return None
        self._start(round_id, now_kst.date(), kind, setting, request_id)
        return round_id

    def _start(
        self,
        round_id: int,
        trade_date,
        kind: RoundKind,
        setting,
        request_id: str,
    ) -> None:
        """회차 태스크 + 끝 확인 콜백 + 감시 태스크 (design §3.3·§3.4)."""
        task = asyncio.create_task(
            self._runner.run(  # type: ignore[attr-defined]
                round_id=round_id,
                trade_date=trade_date,
                kind=kind,
                setting=setting,
                request_id=request_id,
            ),
            name=f"market-analysis-round-{round_id}",
        )
        task.add_done_callback(self._on_round_done(round_id, request_id))
        self._task = task
        watcher = asyncio.create_task(
            self._watch_round(round_id, task, request_id),
            name=f"market-analysis-watch-{round_id}",
        )
        self._watchers.add(watcher)
        watcher.add_done_callback(self._watchers.discard)

    def _on_round_done(self, round_id: int, request_id: str):
        """회차 태스크가 어떻게 끝났는지 남긴다 — 예전엔 아무도 보지 않아 조용히
        죽은 회차의 흔적이 없었다 (회차 451·474)."""

        def callback(task: asyncio.Task) -> None:
            log = {"request_id": request_id, "round_id": round_id}
            if task.cancelled():
                self._logger.warning("market_analysis round task cancelled", **log)
                return
            error = task.exception()
            if error is not None:
                self._logger.error(
                    "market_analysis round task ended with error",
                    exception=error,
                    **log,
                )
                return
            self._logger.info("market_analysis round task finished", **log)

        return callback

    async def _watch_round(
        self, round_id: int, task: asyncio.Task, request_id: str
    ) -> None:
        """회차 전체 상한 — 넘으면 취소 → 유예 → running 이면 failed 로 닫는다."""
        done, _ = await asyncio.wait({task}, timeout=self._budget.round_max_s)
        if done:
            return
        stage = self._stage_of(round_id)
        self._logger.error(
            "market_analysis round over budget",
            request_id=request_id,
            round_id=round_id,
            stage=stage,
            limit_s=self._budget.round_max_s,
        )
        task.cancel()
        done, _ = await asyncio.wait({task}, timeout=self._budget.round_grace_s)
        if not done and self._task is task:
            # 취소도 듣지 않는 태스크 — 놓아 주어 다음 회차를 막지 않는다
            self._logger.error(
                "market_analysis round task abandoned",
                request_id=request_id,
                round_id=round_id,
                stage=stage,
            )
            self._task = None
        await self._rounds.fail_if_running(
            round_id=round_id, error=f"ROUND_TIMEOUT({stage})", request_id=request_id
        )

    def _stage_of(self, round_id: int) -> str:
        current = getattr(self._runner, "current_stage", None)
        return current(round_id) if callable(current) else "unknown"

    async def _skip_reason(
        self, enabled: bool, trade_date, round_id: int, request_id: str
    ) -> SkipReason | None:
        if not enabled:
            return SkipReason.DISABLED
        if RoundSchedulePolicy.is_weekend(trade_date):
            return SkipReason.WEEKEND
        if self.running or await self._rounds.any_running(
            exclude_id=round_id, request_id=request_id
        ):
            return SkipReason.BUSY
        return None

    async def wait_idle(self) -> None:
        if self._task is not None:
            await self._task

    async def stop(self) -> None:
        """실행 중 회차를 취소한다. 남은
        running 행은 다음 기동의 recover 가 회수한다."""
        if self._task is not None and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
        self._task = None
