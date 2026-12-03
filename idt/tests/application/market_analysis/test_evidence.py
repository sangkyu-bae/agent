"""prefetch 계획·실행 · 근거 블록 렌더 (design §2.3, §1.1-5)."""

from __future__ import annotations

import dataclasses
import json
from datetime import date

from src.application.market_analysis.evidence import (
    plan_prefetch,
    render_evidence,
    run_prefetch,
)
from src.domain.market_analysis.report import EvidenceKey
from src.domain.market_analysis.runtime import ToolOutcome, ToolSource
from src.domain.market_analysis.sector import SectorInfo
from src.domain.market_analysis.setting import MarketAnalysisSetting

from .fakes import FakeTools

SETTING = dataclasses.replace(
    MarketAnalysisSetting.defaults(),
    kis_server_id="kis-1",
    dart_server_id="dart-1",
    perplexity_server_id="pplx-1",
)
TODAY = date(2026, 11, 26)


def _keys(calls):
    return [c.key for c in calls]


ELEC = SectorInfo("전기·전자", "0013", "kis", "mid", "kospi")


def test_plan_covers_all_sources_when_servers_configured():
    calls = plan_prefetch(
        symbol="005930", name="삼성전자", setting=SETTING, today=TODAY, sector=ELEC
    )
    by_key = {c.key: c for c in calls}
    assert set(by_key) == set(EvidenceKey)
    assert by_key[EvidenceKey.QUOTE].tool == "get_quote"
    # ma-judgement-criteria O3: 52주 고점용 250봉
    assert by_key[EvidenceKey.DAILY].args == {
        "symbol": "005930",
        "interval": "D",
        "limit": 250,
    }
    assert by_key[EvidenceKey.SECTOR_INDEX].args == {"index": "0013", "limit": 25}
    assert by_key[EvidenceKey.BOARD_INDEX].args == {"index": "KOSPI", "limit": 25}
    assert by_key[EvidenceKey.INVESTOR].args == {"symbol": "005930", "days": 20}
    assert by_key[EvidenceKey.DART_FINANCIALS].args == {
        "symbol": "005930",
        "year": 2025,
        "report": "annual",
    }
    assert by_key[EvidenceKey.RESEARCH].source is ToolSource.PERPLEXITY
    assert "삼성전자" in by_key[EvidenceKey.RESEARCH].args["query"]
    assert by_key[EvidenceKey.NEWS].source is ToolSource.TAVILY


def test_plan_skips_unconfigured_servers():
    setting = dataclasses.replace(
        SETTING, dart_server_id=None, perplexity_server_id=None
    )
    keys = _keys(
        plan_prefetch(symbol="005930", name="삼성전자", setting=setting, today=TODAY)
    )
    assert EvidenceKey.DART_FINANCIALS not in keys and EvidenceKey.RESEARCH not in keys
    assert EvidenceKey.QUOTE in keys and EvidenceKey.NEWS in keys


async def test_run_prefetch_returns_outcome_per_key():
    tools = FakeTools()
    calls = plan_prefetch(
        symbol="005930", name="삼성전자", setting=SETTING, today=TODAY
    )
    outcomes = await run_prefetch(
        tools, calls, setting=SETTING, run_as_user_id="7", request_id="r"
    )
    # 섹터를 모르면 업종·시장 지수는 계획에 없다
    assert set(outcomes) == set(EvidenceKey) - {
        EvidenceKey.SECTOR_INDEX,
        EvidenceKey.BOARD_INDEX,
    }
    assert tools.news_calls[0]["days"] == 7
    kis = [c for c in tools.calls if c[0] is ToolSource.KIS]
    assert {c[1] for c in kis} == {
        "get_quote",
        "get_price_history",
        "compute_indicators",
        "get_investor_flow",
    }


def _ok(tool, payload, source=ToolSource.KIS):
    return ToolOutcome(
        source=source,
        tool=tool,
        args={"symbol": "005930"},
        payload=payload,
        text=json.dumps(payload, ensure_ascii=False),
    )


def test_render_labels_sources_and_marks_missing():
    outcomes = {
        EvidenceKey.QUOTE: _ok("get_quote", {"price": "70000"}),
        EvidenceKey.DAILY: ToolOutcome(
            source=ToolSource.KIS,
            tool="get_price_history",
            is_error=True,
            error_code="KIS_TIMEOUT",
        ),
    }
    text = render_evidence(
        (EvidenceKey.QUOTE, EvidenceKey.DAILY, EvidenceKey.INDICATORS), outcomes
    )
    # 근거 JSON 은 토큰을 아끼려 공백 없이 압축한다
    assert "[근거 quote · kis:get_quote]" in text and '"price":"70000"' in text
    assert "[근거 daily · kis:get_price_history] 데이터 없음 (KIS_TIMEOUT)" in text
    assert "[근거 indicators] 데이터 없음 (조회 안 함)" in text


def test_render_bounds_each_item_and_total():
    big = _ok("get_price_history", {"bars": ["x" * 50 for _ in range(1000)]})
    text = render_evidence(
        (EvidenceKey.DAILY,), {EvidenceKey.DAILY: big}, per_item=1000, total=1500
    )
    assert len(text) <= 1500 + 200
    assert "(잘림)" in text


# ── module-10 실측 G1: 재무 증감 4/44 소오차 → 코드가 미리 계산 ──


def _fin_item(account, current, previous, statement="IS"):
    return {
        "statement": statement,
        "account": account,
        "current_amount": current,
        "previous_amount": previous,
        "currency": "KRW",
    }


def test_financial_changes_compute_amount_and_rate_deterministically():
    from src.application.market_analysis.evidence import financial_changes

    rows = financial_changes(
        {
            "items": [
                # 실측(HC홈센타) 오차 사례: 에이전트는 -19.02%·-12.53% 로 썼다
                _fin_item("매출액", 298_824_352_914, 369_039_055_143),
                _fin_item("유동자산", 135_639_915_524, 155_082_911_584, "BS"),
                # 흑자 → 적자: 에이전트는 -250.34% 를 썼지만 비율 자체가 뜻이 없다
                _fin_item("영업이익", -18_513_534_433, 12_312_167_768),
            ]
        }
    )
    by = {r["account"]: r for r in rows}
    assert by["매출액"]["change"] == -70_214_702_229
    assert by["매출액"]["change_rate"] == "-19.03"
    assert by["유동자산"]["change"] == -19_442_996_060
    assert by["유동자산"]["change_rate"] == "-12.54"
    assert by["영업이익"]["change"] == -30_825_702_201
    assert by["영업이익"]["change_rate"] is None


def test_financial_changes_skip_rate_when_base_zero_or_sign_flips():
    from src.application.market_analysis.evidence import financial_changes

    rows = financial_changes(
        {
            "items": [
                _fin_item("당기순이익", -5_000, 10_000),  # 흑자 → 적자: 비율 의미 없음
                _fin_item("기타", 100, 0),
                _fin_item("값없음", None, 100),
            ]
        }
    )
    by = {r["account"]: r for r in rows}
    assert by["당기순이익"]["change"] == -15_000
    assert by["당기순이익"]["change_rate"] is None
    assert by["기타"]["change_rate"] is None
    assert "값없음" not in by  # 금액이 없으면 행을 만들지 않는다
    assert financial_changes({"no_items": 1}) == []
    assert financial_changes(None) == []


def test_render_puts_computed_changes_before_raw_financials():
    payload = {"items": [_fin_item("매출액", 1_200, 1_000)]}
    text = render_evidence(
        (EvidenceKey.DART_FINANCIALS,),
        {EvidenceKey.DART_FINANCIALS: _ok("get_financials", payload, ToolSource.DART)},
    )
    calc_at = text.index("[계산 dart_financials")
    raw_at = text.index("[근거 dart_financials · dart:get_financials]")
    assert calc_at < raw_at  # 원문이 잘려도 계산값은 남는다
    assert "매출액" in text and "증감액 200" in text and "증감률 20.00%" in text
    assert "직접 계산하지" in text


# ── 리포트 표현 보강: 수급 거래대금 단위 (에이전트가 단위를 추측했다) ──


def test_render_states_investor_amount_unit():
    """KIS *_net_amount 는 백만 원 — 실측 amount/(qty×close) 중앙값 0.9986e-6."""
    payload = {
        "symbol": "005930",
        "days": [
            {
                "date": "2026-11-26",
                "close": "9000",
                "individual_net_qty": -15670,
                "individual_net_amount": "-143",
            }
        ],
    }
    text = render_evidence(
        (EvidenceKey.INVESTOR,),
        {EvidenceKey.INVESTOR: _ok("get_investor_flow", payload)},
    )
    unit_at = text.index("[단위 investor]")
    raw_at = text.index("[근거 investor · kis:get_investor_flow]")
    assert unit_at < raw_at
    assert "백만 원" in text and "추정하지 않는다" in text


def test_unit_note_is_absent_when_investor_failed():
    failed = ToolOutcome(
        source=ToolSource.KIS,
        tool="get_investor_flow",
        is_error=True,
        error_code="KIS_TIMEOUT",
    )
    text = render_evidence((EvidenceKey.INVESTOR,), {EvidenceKey.INVESTOR: failed})
    assert "[단위 investor]" not in text and "데이터 없음 (KIS_TIMEOUT)" in text


def test_index_evidence_follows_the_sector_and_board():
    kosdaq = SectorInfo("IT 서비스", "1033", "dart", "ksic", "kosdaq")
    by_key = {
        c.key: c
        for c in plan_prefetch(
            symbol="030520", name="한컴", setting=SETTING, today=TODAY, sector=kosdaq
        )
    }
    assert by_key[EvidenceKey.SECTOR_INDEX].args["index"] == "1033"
    assert by_key[EvidenceKey.BOARD_INDEX].args["index"] == "KOSDAQ"


def test_unknown_sector_skips_the_sector_index_but_keeps_the_board():
    board_only = SectorInfo(None, None, "unknown", None, "kosdaq")
    keys = _keys(
        plan_prefetch(
            symbol="030520",
            name="한컴",
            setting=SETTING,
            today=TODAY,
            sector=board_only,
        )
    )
    assert EvidenceKey.SECTOR_INDEX not in keys and EvidenceKey.BOARD_INDEX in keys
    keys = _keys(
        plan_prefetch(symbol="030520", name="한컴", setting=SETTING, today=TODAY)
    )
    assert EvidenceKey.SECTOR_INDEX not in keys and EvidenceKey.BOARD_INDEX not in keys


# ── ma-judgement-criteria m7 실측 결함 ① — 일봉은 최근 봉만 간단한 표로 ──────


def test_daily_evidence_shows_the_most_recent_bars_compactly():
    from src.application.market_analysis.evidence import DAILY_RENDER_BARS

    bars = [
        {
            "ts": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}T00:00:00+09:00",
            "open": str(100 + i),
            "high": str(101 + i),
            "low": str(99 + i),
            "close": str(100 + i),
            "volume": 1000 + i,
            "provisional": i == 249,
        }
        for i in range(250)
    ]
    outcomes = {EvidenceKey.DAILY: _ok("get_price_history", {"bars": bars})}
    text = render_evidence((EvidenceKey.DAILY,), outcomes)
    assert f"최근 {DAILY_RENDER_BARS}봉" in text and "전체 250봉" in text
    # 마지막(가장 최근) 봉은 보이고, 첫 봉은 보이지 않는다
    assert "349 350 348 349 1249 미확정" in text.replace(",", "")
    assert "2026-01-01" not in text
    assert DAILY_RENDER_BARS == 60


def test_daily_evidence_without_bars_falls_back_to_raw():
    outcomes = {EvidenceKey.DAILY: _ok("get_price_history", {"weird": 1})}
    assert '"weird":1' in render_evidence((EvidenceKey.DAILY,), outcomes)


# ── dart-latest-financials §3.2·§8.3: 최신 정기보고서 근거 ──


def _dart_calls(today):
    calls = plan_prefetch(
        symbol="005930", name="삼성전자", setting=SETTING, today=today
    )
    return {c.key: c for c in calls if c.source is ToolSource.DART}


def test_plan_fetches_latest_filing_with_one_step_fallback():
    by_key = _dart_calls(date(2026, 12, 1))
    annual = by_key[EvidenceKey.DART_FINANCIALS]
    assert annual.args == {"symbol": "005930", "year": 2025, "report": "annual"}
    assert annual.fallback_args == {
        "symbol": "005930",
        "year": 2024,
        "report": "annual",
    }
    latest = by_key[EvidenceKey.DART_FINANCIALS_LATEST]
    assert latest.tool == "get_financials"
    assert latest.args == {"symbol": "005930", "year": 2026, "report": "q3"}
    assert latest.fallback_args == {"symbol": "005930", "year": 2026, "report": "half"}


def test_plan_skips_latest_when_it_is_the_annual_report():
    # 4/1~5/15: 최신 = 전년 사업보고서 — 같은 걸 두 번 부르지 않는다
    assert EvidenceKey.DART_FINANCIALS_LATEST not in _dart_calls(date(2026, 4, 20))


def test_plan_has_no_fallback_when_previous_is_the_annual():
    latest = _dart_calls(date(2026, 6, 1))[EvidenceKey.DART_FINANCIALS_LATEST]
    assert latest.args["report"] == "q1"
    assert latest.fallback_args is None


def test_financial_section_reads_latest_before_annual():
    from src.domain.market_analysis.report import SECTION_EVIDENCE
    from src.domain.market_analysis.value_objects import AgentRole

    keys = SECTION_EVIDENCE[AgentRole.SECTION_FINANCIAL]
    assert keys.index(EvidenceKey.DART_FINANCIALS_LATEST) < keys.index(
        EvidenceKey.DART_FINANCIALS
    )


def _fin_call(fallback=True):
    from src.application.market_analysis.evidence import PrefetchCall

    return PrefetchCall(
        EvidenceKey.DART_FINANCIALS_LATEST,
        ToolSource.DART,
        "get_financials",
        {"symbol": "005930", "year": 2026, "report": "q3"},
        fallback_args=(
            {"symbol": "005930", "year": 2026, "report": "half"} if fallback else None
        ),
    )


async def test_run_prefetch_retries_empty_result_with_fallback_args():
    tools = FakeTools()
    tools.payloads["get_financials"] = lambda args: {
        "year": args["year"],
        "report": args["report"],
        "items": [] if args["report"] == "q3" else [_fin_item("매출액", 1, 1)],
    }
    outcomes = await run_prefetch(
        tools, [_fin_call()], setting=SETTING, run_as_user_id="7", request_id="r"
    )
    assert [c[2]["report"] for c in tools.calls] == ["q3", "half"]
    assert outcomes[EvidenceKey.DART_FINANCIALS_LATEST].payload["report"] == "half"


async def test_run_prefetch_does_not_retry_errors_or_without_fallback():
    tools = FakeTools()
    tools.fail.add("get_financials")
    await run_prefetch(
        tools, [_fin_call()], setting=SETTING, run_as_user_id="7", request_id="r"
    )
    assert len(tools.calls) == 1  # 오류는 재호출하지 않는다

    tools = FakeTools()
    tools.payloads["get_financials"] = {"items": []}
    await run_prefetch(
        tools,
        [_fin_call(fallback=False)],
        setting=SETTING,
        run_as_user_id="7",
        request_id="r",
    )
    assert len(tools.calls) == 1


def _q_item(account, statement, current, previous, cum=None, prev_cum=None, period=""):
    return {
        "statement": statement,
        "account": account,
        "current_period": period,
        "current_amount": current,
        "previous_amount": previous,
        "current_cumulative_amount": cum,
        "previous_cumulative_amount": prev_cum,
    }


def test_interim_changes_use_cumulative_for_income_and_year_end_for_balance():
    from src.application.market_analysis.evidence import financial_changes

    rows = financial_changes(
        {
            "year": 2026,
            "report": "q3",
            "items": [
                # 실호출(삼성전자 3분기): 3개월 195,253
                # 누적 500,626 vs 전년 누적 239,768
                _q_item("매출액", "IS", 195_253, 86_061, 500_626, 239_768),
                _q_item("자산총계", "BS", 791_841, 566_942, period="2026.09.30 현재"),
            ],
        }
    )
    by = {r["account"]: r for r in rows}
    assert (by["매출액"]["current"], by["매출액"]["previous"]) == (500_626, 239_768)
    assert by["매출액"]["change"] == 260_858
    assert by["자산총계"]["previous"] == 566_942  # 재무상태는 전년 말


def test_interim_income_without_cumulative_is_skipped_except_q1():
    from src.application.market_analysis.evidence import financial_changes

    half = financial_changes(
        {"year": 2026, "report": "half", "items": [_q_item("매출액", "IS", 10, 8)]}
    )
    assert half == []  # 누적이 없으면 3개월 값을 누적처럼 쓰지 않는다
    q1 = financial_changes(
        {"year": 2026, "report": "q1", "items": [_q_item("매출액", "IS", 10, 8)]}
    )
    assert (q1[0]["current"], q1[0]["previous"]) == (10, 8)  # 1분기는 3개월 = 누적


def _latest_text(payload):
    return render_evidence(
        (EvidenceKey.DART_FINANCIALS_LATEST,),
        {
            EvidenceKey.DART_FINANCIALS_LATEST: _ok(
                "get_financials", payload, ToolSource.DART
            )
        },
    )


def test_render_titles_latest_block_with_report_and_period():
    text = _latest_text(
        {
            "year": 2026,
            "report": "q3",
            "items": [
                _q_item("매출액", "IS", 3, 2, 12, 10),
                _q_item("자산총계", "BS", 5, 4, period="2026.09.30 현재"),
            ],
        }
    )
    head = text.splitlines()[0]
    assert head.startswith(
        "[계산 dart_financials_latest · 2026 3분기보고서 (1~9월 누적)]"
    )
    assert "전년 같은 기간 누적" in head and "2025-12-31" in head
    assert "누적 12" in text and "전년 같은 기간 10" in text
    assert "[근거 dart_financials_latest · dart:get_financials]" in text


def test_render_annual_block_names_the_year():
    payload = {"year": 2025, "report": "annual", "items": [_fin_item("매출액", 12, 10)]}
    text = render_evidence(
        (EvidenceKey.DART_FINANCIALS,),
        {EvidenceKey.DART_FINANCIALS: _ok("get_financials", payload, ToolSource.DART)},
    )
    assert "[계산 dart_financials · 2025 사업보고서 (연간)]" in text
    assert "당기 12 · 전기 10" in text


def test_render_drops_latest_when_fiscal_year_is_not_december():
    text = _latest_text(
        {
            "year": 2026,
            "report": "q3",
            "items": [_q_item("자산총계", "BS", 5, 4, period="2026.06.30 현재")],
        }
    )
    assert "결산월이 12월이 아니어서 제외" in text
    assert "[계산" not in text and '"items"' not in text


def test_render_marks_unfiled_latest_report():
    text = _latest_text({"year": 2026, "report": "half", "items": []})
    assert "[근거 dart_financials_latest] 데이터 없음 (보고서 미제출)" in text


# ── dart-latest-financials Act-1: 연결재무제표가 없는 회사(실측 카카오뱅크) ──


def _cfs_less(args):
    # 실호출(2026-12-03, 323410): CFS 요청은 items=[]·available_fs=["OFS"],
    # fs="OFS" 로 다시 부르면 항목이 온다
    if args.get("fs") == "OFS":
        return {
            "year": args["year"],
            "report": args["report"],
            "fs": "OFS",
            "available_fs": ["OFS"],
            "items": [_fin_item("매출액", 1, 1)],
        }
    return {
        "year": args["year"],
        "report": args["report"],
        "fs": "CFS",
        "available_fs": ["OFS"],
        "items": [],
    }


async def test_run_prefetch_retries_with_ofs_before_falling_back():
    tools = FakeTools()
    tools.payloads["get_financials"] = _cfs_less
    outcomes = await run_prefetch(
        tools, [_fin_call()], setting=SETTING, run_as_user_id="7", request_id="r"
    )
    # 앞 보고서로 내려가지 않고 같은 보고서를 별도재무제표로 다시 부른다
    assert [(c[2]["report"], c[2].get("fs")) for c in tools.calls] == [
        ("q3", None),
        ("q3", "OFS"),
    ]
    payload = outcomes[EvidenceKey.DART_FINANCIALS_LATEST].payload
    assert payload["fs"] == "OFS" and payload["items"]


async def test_ofs_retry_carries_into_fallback_when_still_empty():
    tools = FakeTools()

    def unfiled_q3(args):
        if args["report"] == "q3":
            return {**_cfs_less(args), "items": []}
        return _cfs_less(args)

    tools.payloads["get_financials"] = unfiled_q3
    await run_prefetch(
        tools, [_fin_call()], setting=SETTING, run_as_user_id="7", request_id="r"
    )
    # q3 CFS(빈) → q3 OFS(빈, 미제출) → half 는 처음부터 OFS
    assert [(c[2]["report"], c[2].get("fs")) for c in tools.calls] == [
        ("q3", None),
        ("q3", "OFS"),
        ("half", "OFS"),
    ]


def test_render_does_not_call_cfs_less_company_unfiled():
    text = _latest_text(
        {"year": 2026, "report": "q3", "available_fs": ["OFS"], "items": []}
    )
    assert "보고서 미제출" not in text
    assert "연결재무제표 없음" in text
