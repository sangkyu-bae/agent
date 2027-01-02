"""종목 선별 규칙 비교 — 회차 기록을 규칙별로 다시 골라 이후 수익률을 잰다.

Design Ref: ma-candidate-selection §4~§6
- DB 는 읽기만 하고, KIS 는 일봉 조회(get_price_history)만 부른다.
- 진행 중인 회차가 있으면 시작하지 않는다 (종료 코드 2). 조회 중에 회차가 시작되면
  받은 만큼 저장하고 멈춘다. 다시 실행하면 이어서 받는다.
- 일봉과 결과는 --out 폴더(git 제외)에 둔다. 같은 자료로 다시 실행하면 결과가 같다.
- 규칙 경계값과 합격 기준은 domain 에 고정돼 있다. 결과를 보고 바꾸지 않는다.

    cd idt
    uv run python -m scripts.measure_candidate_selection \
        --since 2026-11-26 --until 2026-12-29                                # 탐색
    uv run python -m scripts.measure_candidate_selection --since 2026-12-30  # 판정
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import os
import sys
from collections.abc import AsyncIterator, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from src.application.market_analysis.selection_study_run import (
    MetricLine,
    RuleLine,
    StudyInput,
    StudyReport,
    build_report,
    parse_bars,
)
from src.domain.market_analysis.outcome import HORIZONS
from src.domain.market_analysis.round import KST_OFFSET
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.selection_rules import (
    LIMITS,
    SEED,
    SelectionRule,
    StudyBar,
)
from src.domain.market_analysis.selection_study import (
    COST_PCT,
    EXIT,
    STOP_PCT,
    ExitAssumption,
    PriceMode,
)
from src.domain.market_analysis.selection_verdict import (
    INTERIM_DAYS,
    MIN_DAYS,
    MIN_REGIME_DAYS,
    Comparison,
    Difference,
    Interval,
    Verdict,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

REQUEST_ID = "measure-candidate-selection"
LOOKBACK_DAYS = 45
HISTORY_LIMIT = 200
CHUNK = 50
"""이만큼 받을 때마다 저장하고 진행 중인 회차가 생겼는지 다시 본다."""
SETTLE = time(18, 0)
"""국내 일봉이 확정되는 시각 (KST). KIS 서버의 미확정 판정과 같다."""
DEFAULT_OUT = Path("tmp/candidate-selection")


def _over(rule: SelectionRule) -> str:
    return f"{LIMITS[rule][1]}% 초과 제외"


RULE_LABELS = {
    None: "실제 분석한 종목",
    SelectionRule.CURRENT: "지금 순서 (재현)",
    SelectionRule.NO_OVERHEAT: f"이격 {_over(SelectionRule.NO_OVERHEAT)}",
    SelectionRule.NO_SURGE: f"당일 +{_over(SelectionRule.NO_SURGE)}",
    SelectionRule.NO_VOLATILE: f"ATR {_over(SelectionRule.NO_VOLATILE)}",
    SelectionRule.FEWEST: "신호 적은 순 (대조)",
    SelectionRule.RANDOM: "무작위 (대조)",
}
VERDICT_LABELS = {
    Verdict.EXPLORE: "판정하지 않음",
    Verdict.WAIT: "기록이 더 필요함",
    Verdict.STOP: "중단",
    Verdict.PASS: "합격",
    Verdict.FAIL: "불합격",
}


class RoundRunningError(RuntimeError):
    """진행 중인 회차가 있어 KIS 를 부르지 않는다."""


@dataclass(frozen=True)
class Options:
    since: date
    until: date
    price: PriceMode
    offline: bool
    out: Path


@dataclass(frozen=True)
class Deps:
    store: Any
    """rounds · regimes · any_running"""
    settings: Any
    tools: Any
    now_kst: datetime


def last_confirmed_day(now_kst: datetime) -> date:
    """일봉이 확정된 마지막 평일. 휴장일은 모르며, 그날 봉이 없을 뿐이다."""
    day = now_kst.date()
    if now_kst.time() < SETTLE:
        day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


# ── 일봉 파일 ───────────────────────────────────────────────────────────────


class BarFile:
    """종목 → {start, end, bars}. 종목은 통째로 바꾼다 (수정주가 기준을 섞지 않는다)."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._data: dict[str, dict[str, Any]] = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        )

    def has(self, symbol: str, start: date, end: date) -> bool:
        kept = self._data.get(symbol)
        return (
            kept is not None
            and kept["start"] <= start.isoformat()
            and kept["end"] >= end.isoformat()
        )

    def last_end(self, symbols: Iterable[str]) -> date | None:
        ends = [self._data[s]["end"] for s in symbols if s in self._data]
        return date.fromisoformat(max(ends)) if ends else None

    def put(self, symbol: str, start: date, end: date, bars: list[Any]) -> None:
        self._data[symbol] = {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "bars": bars,
        }

    def bars(self, symbol: str) -> list[StudyBar]:
        return parse_bars(self._data[symbol]["bars"])

    def save(self) -> None:
        _write(self._path, json.dumps(self._data, ensure_ascii=False))


def _write(path: Path, text: str) -> None:
    """임시 파일에 쓰고 이름을 바꾼다 — 중간에 멈춰도 원래 파일이 남는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


async def _check_idle(deps: Deps) -> None:
    if await deps.store.any_running(exclude_id=None, request_id=REQUEST_ID):
        raise RoundRunningError


async def _fetch_missing(
    file: BarFile,
    symbols: Sequence[str],
    start: date,
    end: date,
    setting: MarketAnalysisSetting,
    deps: Deps,
) -> None:
    missing = [s for s in symbols if not file.has(s, start, end)]
    for i in range(0, len(missing), CHUNK):
        await _check_idle(deps)
        chunk = missing[i : i + CHUNK]
        got = await asyncio.gather(
            *(_history(s, start, end, setting, deps) for s in chunk)
        )
        for symbol, bars in zip(chunk, got, strict=True):
            if bars is not None:
                file.put(symbol, start, end, bars)
        file.save()
        print(f"일봉 {i + len(chunk)}/{len(missing)}", file=sys.stderr)


async def _history(
    symbol: str, start: date, end: date, setting: MarketAnalysisSetting, deps: Deps
) -> list[Any] | None:
    """확정 봉의 원래 값. 두 번 실패하거나 응답이 잘리면 None."""
    for _ in range(2):
        outcome = await deps.tools.call(
            source=ToolSource.KIS,
            server_id=setting.kis_server_id or "",
            tool="get_price_history",
            args={
                "symbol": symbol,
                "interval": "D",
                "start": start.isoformat(),
                "end": end.isoformat(),
                "limit": HISTORY_LIMIT,
                "adjusted": True,
            },
            run_as_user_id=setting.run_as_user_id or "",
            request_id=REQUEST_ID,
        )
        payload = outcome.payload
        if outcome.is_error or not isinstance(payload, dict):
            continue
        bars = [b for b in payload.get("bars") or [] if not b.get("provisional")]
        if bars and not payload.get("truncated"):
            return bars
    return None


# ── 실행 ────────────────────────────────────────────────────────────────────


async def execute(options: Options, deps: Deps) -> Path | None:
    """결과 파일 경로. 기간에 분석한 회차가 없으면 None."""
    if not options.offline:
        await _check_idle(deps)
    rounds = await deps.store.rounds(options.since, options.until)
    symbols = sorted({r.symbol for x in rounds for r in x.rows})
    if not symbols:
        return None
    setting = await deps.settings.get(REQUEST_ID)
    # 시작일이 다른 실행이 서로의 일봉을 바꾸면 앞 결과를 다시 만들 수 없다
    file = BarFile(options.out / f"bars_{options.since}.json")
    start = min(r.day for r in rounds) - timedelta(days=LOOKBACK_DAYS)
    if options.offline:
        # 끝 날짜가 이른 종목을 섞으면 그 종목이 거래정지로 보인다
        end = file.last_end(symbols) or last_confirmed_day(deps.now_kst)
    else:
        end = last_confirmed_day(deps.now_kst)
        await _fetch_missing(file, symbols, start, end, setting, deps)
    ready = [s for s in symbols if file.has(s, start, end)]
    data = StudyInput(
        since=options.since,
        rounds=rounds,
        regimes=await deps.store.regimes(options.since, options.until),
        bars={s: file.bars(s) for s in ready},
        price_mode=options.price,
        assume=_assumption(setting),
        failed=tuple(sorted(set(symbols) - set(ready))),
    )
    try:
        report = build_report(data)
    except ValueError:
        return None
    name = f"result_{report.first_day}_{report.last_day}_{options.price.value}.md"
    _write(options.out / name, render(report, data.assume, end))
    return options.out / name


def _assumption(setting: MarketAnalysisSetting) -> ExitAssumption:
    return ExitAssumption(
        setting.trail_activation_pct, setting.trail_pct_bull, setting.trail_pct_other
    )


async def main_code(options: Options, deps: Deps) -> int:
    try:
        path = await execute(options, deps)
    except RoundRunningError:
        print("진행 중인 회차가 있어 멈췄습니다. 회차가 끝난 뒤 다시 실행하세요.")
        return 2
    if path is None:
        print("기간에 분석한 회차가 없습니다.")
        return 0
    print(path.read_text(encoding="utf-8"))
    print(f"저장: {path}")
    return 0


# ── 출력 (§5) ───────────────────────────────────────────────────────────────


def render(r: StudyReport, assume: ExitAssumption, bars_until: date) -> str:
    parts = [
        f"# 종목 선별 규칙 비교 — {r.first_day} ~ {r.last_day}",
        _header(r, bars_until),
        _match(r),
        *(_rules(r.lines, h) for h in HORIZONS),
        *(_differences(r.comparisons, h) for h in HORIZONS),
        _regimes(r),
        _exit(r.lines, assume),
        _verdicts(r),
    ]
    return "\n\n".join(parts) + "\n"


def _table(head: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def _header(r: StudyReport, bars_until: date) -> str:
    regimes = ", ".join(f"{k} {v}" for k, v in sorted(r.regime_days.items()))
    failed = f" ({', '.join(r.failed)})" if r.failed else ""
    mode = "선별 시점 가격" if r.price_mode is PriceMode.SCAN else "당일 종가"
    rows = [
        ("회차 / 날짜", f"{r.rounds} / {r.days}"),
        ("체제별 날짜 수", regimes),
        ("일봉 기준일", bars_until.isoformat()),
        ("가격 방식", mode),
        ("시드", str(SEED)),
        ("가격 대체 (당일 종가)", f"{r.price_fallback} / {r.candidates}"),
        ("특징 없음", f"{r.no_features} / {r.candidates}"),
        ("거래량 대체 회차 (일봉 거래량)", f"{r.volume_fallback_rounds} / {r.rounds}"),
        ("일봉 실패 종목", f"{len(r.failed)} / {r.symbols}{failed}"),
    ]
    return _table(("항목", "값"), rows)


def _match(r: StudyReport) -> str:
    rows = [
        (name, f"{same} / {total}", f"{same / total:.1%}" if total else "-")
        for name, (same, total) in (
            ("거래량 저장 회차", r.match.recorded),
            ("거래량 대체 회차", r.match.fallback),
        )
    ]
    head = "## 일치율 — 지금 순서의 재현과 실제 분석한 종목\n\n"
    return head + _table(("구분", "같은 종목", "일치율"), rows)


def _rules(lines: Iterable[RuleLine], horizon: int) -> str:
    def row(line: RuleLine) -> tuple[str, ...]:
        m: MetricLine = line.metrics[horizon]
        return (
            RULE_LABELS[line.rule],
            f"{line.picked:g}",
            str(m.days),
            _pct(m.mean),
            _pct(m.vs_pool),
            _pct(m.median),
            str(m.pending),
            str(m.halted),
        )

    head = (
        "규칙",
        "고른 종목",
        "날짜 수",
        "하루 평균 %",
        "당일 후보 대비 %p",
        "종목 중앙값 %",
        "미도래",
        "거래정지·봉 없음",
    )
    return f"## {horizon}거래일 수익률 (비용 {COST_PCT}% 차감)\n\n" + _table(
        head, (row(line) for line in lines)
    )


def _differences(comparisons: Iterable[Comparison], horizon: int) -> str:
    def row(c: Comparison) -> tuple[str, ...]:
        d: Difference = c.by_horizon[horizon]
        b = d.interval if d.n >= MIN_REGIME_DAYS else None
        spans = (b.ci95, b.ci983, b.block95, b.block983) if b else (None,) * 4
        return (
            RULE_LABELS[c.rule],
            str(d.n),
            _pct(d.mean),
            *(_span(s) for s in spans),
            f"{d.wins} / {d.n}",
        )

    head = (
        "규칙",
        "날짜 수",
        "평균 차이 %p",
        "95% 구간",
        "98.3% 구간",
        "5일 묶음 95% 구간",
        "5일 묶음 98.3% 구간",
        "이긴 날",
    )
    note = f"날짜가 {MIN_REGIME_DAYS}일 미만이면 구간을 표시하지 않는다."
    return f"## 지금 순서와의 차이 — {horizon}거래일\n\n{note}\n\n" + _table(
        head, (row(c) for c in comparisons)
    )


def _regimes(r: StudyReport) -> str:
    names = sorted(r.regime_days)
    rows = []
    for c in r.comparisons:
        found = c.by_horizon[5].by_regime
        cells = (
            f"{_pct(found[n][1])} ({found[n][0]}일)" if n in found else "-"
            for n in names
        )
        rows.append((RULE_LABELS[c.rule], *cells))
    return "## 체제별 5거래일 차이 (%p)\n\n" + _table(("규칙", *names), rows)


def _exit(lines: Iterable[RuleLine], assume: ExitAssumption) -> str:
    rows = []
    for line in lines:
        m = line.metrics[EXIT]
        name = RULE_LABELS[line.rule]
        rows.append((name, str(m.days), _pct(m.mean), _pct(m.median)))
    note = (
        f"손절 {STOP_PCT}% 는 가정이다(분석하지 않은 종목은 손절가가 없다). "
        f"트레일링은 지금 설정(+{assume.activation_pct}% 도달 뒤 고점 대비 "
        f"{assume.trail_pct_bull}%·{assume.trail_pct_other}%)을 일봉으로 근사했다. "
        "판정에는 쓰지 않는다."
    )
    table = _table(("규칙", "날짜 수", "하루 평균 %", "종목 중앙값 %"), rows)
    return f"## 청산 근사 (참고)\n\n{note}\n\n{table}"


def _verdicts(r: StudyReport) -> str:
    rows = [
        (RULE_LABELS[rule], VERDICT_LABELS[j.verdict], " / ".join(j.reasons) or "-")
        for rule, j in r.judgements.items()
    ]
    note = (
        "측정이 끝난 날(5·10거래일 값이 모두 있는 날) 중 "
        f"첫 {MIN_DAYS}일로만 판정하고, 첫 {INTERIM_DAYS}일로 한 번 중간 확인한다."
    )
    return f"## 판정\n\n{note}\n\n" + _table(("규칙", "판정", "이유"), rows)


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:+.2f}"


def _span(value: Interval | None) -> str:
    return "-" if value is None else f"{value[0]:+.2f} ~ {value[1]:+.2f}"


# ── 조립 ────────────────────────────────────────────────────────────────────


class _Store:
    """측정 조회 + 진행 중 회차 확인."""

    def __init__(self, factory: Any, logger: Any) -> None:
        from src.infrastructure.market_analysis.round_repository import RoundRepository
        from src.infrastructure.market_analysis.selection_study_repository import (
            SelectionStudyRepository,
        )

        study = SelectionStudyRepository(factory)
        self.rounds, self.regimes = study.rounds, study.regimes
        self.any_running = RoundRepository(factory, logger).any_running


@asynccontextmanager
async def _deps() -> AsyncIterator[Deps]:
    """앱 모듈의 조립 함수만 빌린다. 앱을 띄우지 않으므로 스케줄러는 돌지 않는다."""
    logging.disable(logging.INFO)  # 앱 로그가 결과 표와 섞이지 않게 한다
    for key in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"):
        os.environ[key] = "false"
    from dotenv import load_dotenv

    load_dotenv(Path.cwd() / ".env")  # worktree 에서 실행해도 지금 폴더의 설정을 쓴다
    from src.api.main import _market_analysis_platform
    from src.infrastructure.logging import get_logger
    from src.infrastructure.market_analysis.adapters.market_tools import (
        PlatformMarketTools,
    )
    from src.infrastructure.market_analysis.round_repository import (
        SessionSettingReader,
    )
    from src.infrastructure.persistence.database import get_engine, get_session_factory

    logger, factory = get_logger(__name__), get_session_factory()
    platform = _market_analysis_platform(None, None)
    tools = PlatformMarketTools(
        server_finder=platform.mcp_server_finder,
        client_factory=platform.mcp_client_factory,
        news_search=platform.news_search,
        logger=logger,
    )
    now = datetime.now(UTC).replace(tzinfo=None) + KST_OFFSET
    try:
        yield Deps(
            _Store(factory, logger), SessionSettingReader(factory, logger), tools, now
        )
    finally:
        await get_engine().dispose()


def _options(argv: Sequence[str] | None = None) -> Options:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    today = (datetime.now(UTC) + KST_OFFSET).date()
    day = date.fromisoformat
    parser.add_argument("--since", required=True, type=day, help="이 날짜 이후 회차")
    parser.add_argument("--until", default=today, type=day, help="이 날짜까지 (오늘)")
    parser.add_argument(
        "--price", default=PriceMode.SCAN, type=PriceMode, choices=list(PriceMode)
    )
    parser.add_argument("--offline", action="store_true", help="저장된 일봉만 사용")
    parser.add_argument("--out", default=DEFAULT_OUT, type=Path)
    return Options(**vars(parser.parse_args(argv)))


async def _main(options: Options) -> int:
    async with _deps() as deps:
        return await main_code(options, deps)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # 파일로 넘기면 cp949 로 쓴다
    sys.exit(asyncio.run(_main(_options())))
