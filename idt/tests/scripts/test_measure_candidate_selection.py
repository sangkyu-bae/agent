"""ma-candidate-selection §8.3 R4~R7 — 측정 명령 (가짜 KIS·저장소, 임시 폴더)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

import pytest
from scripts.measure_candidate_selection import (
    CHUNK,
    Deps,
    Options,
    RoundRunningError,
    _differences,
    execute,
    last_confirmed_day,
    main_code,
)
from src.domain.market_analysis.runtime import ToolOutcome
from src.domain.market_analysis.selection_rules import SelectionRule
from src.domain.market_analysis.selection_study import (
    PriceMode,
    StudyRound,
    StudyRow,
)
from src.domain.market_analysis.selection_verdict import CONFIRM_FROM, compare
from src.domain.market_analysis.setting import MarketAnalysisSetting

DAY = date(2026, 12, 1)
NOW = datetime(2026, 12, 21, 19, 0)  # 월요일 18시 뒤 → 12-21 까지 확정


@dataclass
class FakeStore:
    symbols: list[str] = field(default_factory=lambda: ["A", "B", "C"])
    running: list[bool] = field(default_factory=list)
    empty: bool = False

    async def rounds(self, since, until):
        if self.empty:
            return []
        rows = tuple(
            StudyRow(s, s, ({"rule": "x"},), "over_cap" if i else "done", None)
            for i, s in enumerate(self.symbols)
        )
        return [StudyRound(1, DAY, rows)]

    async def regimes(self, since, until):
        return {DAY: "neutral"}

    async def any_running(self, *, exclude_id, request_id):
        return self.running.pop(0) if self.running else False


class FakeTools:
    def __init__(self, bad=None, truncated=()):
        self.calls: list[dict] = []
        self.bad = dict(bad or {})  # 종목 → 실패할 횟수
        self.truncated = truncated

    async def call(self, *, source, server_id, tool, args, run_as_user_id, request_id):
        assert (tool, server_id, run_as_user_id) == ("get_price_history", "kis", "1")
        self.calls.append(args)
        symbol = args["symbol"]
        if self.bad.get(symbol, 0) > 0:
            self.bad[symbol] -= 1
            return ToolOutcome(source=source, tool=tool, is_error=True, error_code="X")
        day, end = date.fromisoformat(args["start"]), date.fromisoformat(args["end"])
        bars = []
        while day <= end:
            price = str(100 + day.toordinal() % 7)
            prices = dict.fromkeys(("open", "high", "low", "close"), price)
            bars.append({"ts": day.isoformat(), **prices, "volume": 10})
            day += timedelta(days=1)
        payload = {"bars": bars, "truncated": symbol in self.truncated}
        return ToolOutcome(source=source, tool=tool, payload=payload)

    @property
    def asked(self):
        return sorted(c["symbol"] for c in self.calls)


class FakeSettings:
    async def get(self, request_id):
        return MarketAnalysisSetting(kis_server_id="kis", run_as_user_id="1")


def _deps(store=None, tools=None, now=NOW):
    return Deps(store or FakeStore(), FakeSettings(), tools or FakeTools(), now)


def _options(tmp_path, **changes):
    base = {"since": DAY, "until": DAY, "price": PriceMode.SCAN, "offline": False}
    return Options(**{**base, "out": tmp_path, **changes})


def _verdict_table(text):
    return text.split("## 판정\n", 1)[1]


# ── R4 진행 중인 회차 ────────────────────────────────────────────────────────


async def test_running_round_stops_before_any_call(tmp_path):
    deps = _deps(FakeStore(running=[True]))
    with pytest.raises(RoundRunningError):
        await execute(_options(tmp_path), deps)
    assert deps.tools.calls == [] and list(tmp_path.iterdir()) == []


async def test_round_started_midway_keeps_what_was_received(tmp_path):
    symbols = [f"{i:03d}" for i in range(CHUNK + 5)]
    deps = _deps(FakeStore(symbols, running=[False, False, True]))
    with pytest.raises(RoundRunningError):
        await execute(_options(tmp_path), deps)
    assert len(deps.tools.calls) == CHUNK
    again = _deps(FakeStore(symbols))
    await execute(_options(tmp_path), again)
    assert again.tools.asked == symbols[CHUNK:]


async def test_offline_ignores_running_round(tmp_path):
    await execute(_options(tmp_path), _deps())
    deps = _deps(FakeStore(running=[True]))
    assert await execute(_options(tmp_path, offline=True), deps)
    assert deps.tools.calls == []


# ── R5 일봉 파일 재사용 ──────────────────────────────────────────────────────


async def test_second_run_makes_no_calls_and_gives_the_same_file(tmp_path):
    first = _deps()
    path = await execute(_options(tmp_path), first)
    text = path.read_text(encoding="utf-8")
    assert first.tools.asked == ["A", "B", "C"]
    assert first.tools.calls[0]["start"] == "2026-10-17"  # 첫 판단일 45일 전
    assert first.tools.calls[0]["end"] == "2026-12-21"
    second = _deps()
    assert await execute(_options(tmp_path), second) == path
    assert second.tools.calls == []
    assert path.read_text(encoding="utf-8") == text
    assert not list(tmp_path.glob("*.tmp"))


async def test_stale_symbols_are_fetched_whole(tmp_path):
    await execute(_options(tmp_path), _deps(FakeStore(["A", "B"])))
    later = NOW + timedelta(days=1)
    await execute(_options(tmp_path), _deps(FakeStore(["A"]), now=later))
    deps = _deps(FakeStore(["A", "B", "C"]), now=later)
    await execute(_options(tmp_path), deps)
    assert deps.tools.asked == ["B", "C"]
    assert {c["start"] for c in deps.tools.calls} == {"2026-10-17"}


async def test_offline_treats_missing_or_older_files_as_failed(tmp_path):
    """끝 날짜가 다른 종목을 섞으면 늦은 쪽이 거래정지로 보인다."""
    await execute(_options(tmp_path), _deps(FakeStore(["A", "B"])))
    later = NOW + timedelta(days=1)
    await execute(_options(tmp_path), _deps(FakeStore(["A"]), now=later))
    path = await execute(_options(tmp_path, offline=True), _deps())
    assert "일봉 실패 종목 | 2 / 3 (B, C)" in path.read_text(encoding="utf-8")


# ── R6 실패 ──────────────────────────────────────────────────────────────────


async def test_failure_is_retried_once_then_listed(tmp_path):
    deps = _deps(tools=FakeTools(bad={"A": 1, "B": 9}, truncated=("C",)))
    path = await execute(_options(tmp_path), deps)
    assert deps.tools.asked == ["A", "A", "B", "B", "C", "C"]
    text = path.read_text(encoding="utf-8")
    assert "일봉 실패 종목 | 2 / 3 (B, C)" in text
    assert "일봉 실패 종목이 5% 를 넘음" in _verdict_table(text)
    ok = await execute(_options(tmp_path / "ok"), _deps())
    assert "일봉 실패 종목이" not in _verdict_table(ok.read_text(encoding="utf-8"))


# ── R7 출력 ──────────────────────────────────────────────────────────────────


async def test_output_has_every_section(tmp_path):
    path = await execute(_options(tmp_path), _deps())
    text = path.read_text(encoding="utf-8")
    assert path.name == "result_2026-12-01_2026-12-01_scan.md"
    for part in (
        "2026-12-01 ~ 2026-12-01",
        "일봉 기준일",
        "체제별 날짜 수",
        "시드",
        "가격 대체",
        "거래량 대체 회차",
        "특징 없음",
        "일봉 실패 종목",
        "미도래",
        "거래정지",
        "일치율",
        "거래량 저장 회차",
        "당일 후보 대비",
        "종목 중앙값",
        "실제 분석한 종목",
        "95% 구간",
        "98.3% 구간",
        "5일 묶음",
        "이긴 날",
        "체제별 5거래일 차이",
        "청산 근사",
        "손절 7% 는 가정",
        "고른 종목",
        "이격 15% 초과 제외",
        "비용 0.25%",
    ):
        assert part in text, part
    verdicts = _verdict_table(text)
    assert "| 규칙 | 판정 | 이유 |" in verdicts
    assert verdicts.count("판정하지 않음 | --since") == 3


# ── 40일 뒤의 판정 명령 (전체 경로) ──────────────────────────────────────────


class ConfirmStore(FakeStore):
    """날마다 A(급등, 신호 2개)를 분석하고 B(신호 1개)는 상한 초과."""

    async def rounds(self, since, until):
        rush = ({"rule": "x", "values": {"change_pct": 10.0}}, {"rule": "y"})
        rows = (
            StudyRow("A", "A", rush, "done", 5),
            StudyRow("B", "B", ({"rule": "y"},), "over_cap", 9),
        )
        days = (CONFIRM_FROM + timedelta(days=i) for i in range(self.days))
        return [StudyRound(i, d, rows) for i, d in enumerate(days, 1) if d >= since]

    async def regimes(self, since, until):
        return {}

    days = 60


class RisingB(FakeTools):
    """A 는 제자리, B 는 매일 오른다."""

    async def call(self, **kwargs):
        outcome = await super().call(**kwargs)
        for i, bar in enumerate(outcome.payload["bars"]):
            price = str(100 + i if kwargs["args"]["symbol"] == "B" else 100)
            bar.update(dict.fromkeys(("open", "high", "low", "close"), price))
        return outcome


@pytest.mark.parametrize(
    ("since_shift", "days", "surge", "others"),
    [
        (0, 60, "| 합격 | - |", "불합격"),
        (0, 39, "기록이 더 필요함", "기록이 더 필요함"),
        (7, 60, "판정하지 않음 | --since", "판정하지 않음 | --since"),
    ],
)
async def test_confirm_run_end_to_end(tmp_path, since_shift, days, surge, others):
    store = ConfirmStore()
    store.days = days
    now = datetime.combine(CONFIRM_FROM + timedelta(days=80), time(20))
    options = _options(
        tmp_path, since=CONFIRM_FROM + timedelta(days=since_shift), until=now.date()
    )
    path = await execute(options, _deps(store, RisingB(), now))
    rows = _verdict_table(path.read_text(encoding="utf-8")).splitlines()
    found = {r.split(" | ")[0].lstrip("| "): r for r in rows if r.startswith("| ")}
    assert surge in found["당일 +8% 초과 제외"]
    assert others in found["이격 15% 초과 제외"]
    assert "100.0%" in path.read_text(encoding="utf-8")  # 재현 일치율


async def test_periods_do_not_share_bar_files(tmp_path):
    """확인 기간을 실행해도 탐색 결과를 --offline 으로 다시 만들 수 있다."""
    path = await execute(_options(tmp_path), _deps())
    before = path.read_text(encoding="utf-8")
    later = NOW + timedelta(days=7)
    other = _options(tmp_path, since=DAY - timedelta(days=3))
    await execute(other, _deps(FakeStore(["A"]), now=later))
    again = await execute(_options(tmp_path, offline=True), _deps(now=later))
    assert again.read_text(encoding="utf-8") == before


@pytest.mark.parametrize(("days", "shown"), [(9, False), (10, True)])
def test_interval_is_hidden_for_few_days(days, shown):
    """2일치 구간은 +4.07 ~ +4.10 처럼 좁게 나와 확실한 값으로 보인다."""
    values = {DAY + timedelta(days=i): float(i) for i in range(days)}
    zero = dict.fromkeys(values, 0.0)
    both, base = dict.fromkeys((5, 10), values), dict.fromkeys((5, 10), zero)
    c = compare(SelectionRule.NO_SURGE, both, base, {})
    row = _differences([c], 5).splitlines()[-1]
    assert (" ~ " in row) is shown


async def test_no_rounds_returns_nothing(tmp_path):
    deps = _deps(FakeStore(empty=True))
    assert await execute(_options(tmp_path), deps) is None
    assert deps.tools.calls == []


# ── 날짜·종료 코드 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 29, 18, 0), date(2026, 12, 29)),
        (datetime(2026, 12, 29, 17, 59), date(2026, 12, 28)),
        (datetime(2026, 12, 28, 9, 0), date(2026, 12, 25)),  # 월요일 장중 → 금요일
        (datetime(2026, 12, 27, 20, 0), date(2026, 12, 25)),  # 일요일
    ],
)
def test_last_confirmed_day(now, expected):
    assert last_confirmed_day(now) == expected


async def test_exit_codes(tmp_path, capsys):
    assert await main_code(_options(tmp_path), _deps()) == 0
    assert "## 판정" in capsys.readouterr().out
    assert await main_code(_options(tmp_path), _deps(FakeStore(running=[True]))) == 2
    assert await main_code(_options(tmp_path), _deps(FakeStore(empty=True))) == 0
