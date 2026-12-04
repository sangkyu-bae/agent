"""판단 기준 블록 · 판단 사실 블록 — 참고 자료에 넣는 서버 생성 텍스트.

Design Ref: ma-judgement-criteria §5.1, Plan SC-7.
- 수치는 전부 설정값(MarketAnalysisSetting)과 서버 사실(JudgementFacts)에서 온다.
  지침(4,000자 상한)에는 수치표를 두지 않는다 — 지침과 진입 규칙이 어긋나지 않게.
- 진입 규칙(EntryGatePolicy)이 같은 설정 객체를 읽는다. 정렬은 테스트로 고정한다.
- 기준표 문장은 이 프로젝트에서 새로 정했다(prism-insight 문장·수치표를 옮기지 않음).
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from src.domain.market_analysis.financial_health import (
    F2Mode,
    FinancialHealth,
    server_f2,
)
from src.domain.market_analysis.fundamental_server import (
    EarningsFacts,
    server_f1,
    server_f3,
)
from src.domain.market_analysis.judgement_facts import (
    EvidenceStatus,
    JudgementFacts,
    JudgementParams,
    MomentumSignal,
    momentum_signals,
    overheated,
    trend_gate,
)
from src.domain.market_analysis.sector import SectorInfo, overlapping_holdings
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import Regime

REGIME_LABELS = {
    "strong_bull": "강한 상승",
    "bull": "상승",
    "neutral": "중립",
    "bear": "하락",
    "strong_bear": "강한 하락",
}
STATUS_LABELS = {
    "daily": "일봉",
    "indicators": "지표",
    "investor": "수급",
    "sector_index": "업종지수",
    "board_index": "시장지수",
}
RUBRIC = """[점수 기준표]
9~10  재무 확인 4항목 통과, 모멘텀 신호 3개 이상, 60일선 위에서 60일선 상승
7~8   재무 확인 통과(데이터 없음 1개까지), 모멘텀 신호 2개 이상, 추세 게이트 통과
5~6   모멘텀 신호 1개, 추세 게이트 통과
3~4   모멘텀 신호 0개, 또는 추세 게이트에 걸림(이 경우 최대 4점)
1~2   재무 확인 미달 2개 이상, 또는 확인된 중대 악재 공시
손익비·손절폭은 점수에 넣지 않는다(가격 위치 문제 — 서버가 따로 검사한다).
자료가 없다는 사실만으로 감점하지 않는다. 근거 상태 코드를 그대로 적는다."""
_TWO = Decimal("0.01")


def _signed(value: Decimal | None, unit: str = "%") -> str:
    if value is None:
        return "데이터 없음"
    return f"{value.quantize(_TWO, rounding=ROUND_HALF_UP):+}{unit}"


def _vs_ma(close: Decimal | None, ma: Decimal | None) -> str:
    if close is None or ma is None or ma == 0:
        return "데이터 없음"
    return _signed((close / ma - 1) * 100)


def _streak(value: int | None) -> str:
    if value is None:
        return "데이터 없음"
    if value == 0:
        return "순매수·순매도 없음"
    kind = "순매수" if value > 0 else "순매도"
    return f"연속 {kind} {abs(value)}일"


def _status(f: JudgementFacts, key: str) -> str:
    return str(f.status.get(key, EvidenceStatus.NOT_REQUESTED))


def _price_lines(f: JudgementFacts) -> list[str]:
    mas = " / ".join(_vs_ma(f.close, f.ma.get(p)) for p in (5, 20, 60, 120))
    volume = (
        "거래량: 장중 미확정 봉 — VOLUME_SURGE·BREAKOUT 은 판정하지 않음"
        if f.provisional
        else f"거래량 20일 평균 대비 {f.volume_ratio}배"
        if f.volume_ratio is not None
        else f"거래량 배수 데이터 없음 ({_status(f, 'daily')})"
    )
    high = (
        f"최근 {f.high_n_bars}봉 고점 대비 {f.near_high_pct}%"
        if f.near_high_pct is not None
        else f"고점 데이터 없음 ({_status(f, 'daily')})"
    )
    return [
        f"종가 {f.close if f.close is not None else '데이터 없음'} · "
        f"5/20/60/120일선 대비 {mas}",
        f"20일선 기울기 {_signed(f.ma20_slope_pct)} · "
        f"60일선 기울기 {_signed(f.ma60_slope_pct)} · "
        f"RSI(14) {f.rsi14 if f.rsi14 is not None else '데이터 없음'}",
        f"{volume} · {high}",
    ]


def _flow_line(f: JudgementFacts) -> str:
    if f.smart_streak is None:
        return f"수급 데이터 없음 ({_status(f, 'investor')})"
    net = f"{f.smart_net_5d:+,}백만원" if f.smart_net_5d is not None else "데이터 없음"
    return (
        f"외국인+기관 {_streak(f.smart_streak)} · 5일 누적 {net} · "
        f"외국인 {_streak(f.foreign_streak)} · 기관 {_streak(f.institution_streak)}"
    )


def _sector_line(f: JudgementFacts, sector: SectorInfo | None) -> str:
    name = sector.name if sector is not None and sector.name else "미확인"
    if f.sector_change_20d is None:
        return f"업종({name}) 업종 데이터 없음 ({_status(f, 'sector_index')})"
    above = {True: "업종지수 20일선 위", False: "업종지수 20일선 아래"}.get(
        f.sector_above_ma20, "업종지수 20일선 데이터 없음"
    )
    return (
        f"업종({name}) 20봉 {_signed(f.sector_change_20d)} / "
        f"시장 {_signed(f.board_change_20d)} · {above}"
    )


def _signal_lines(f: JudgementFacts, params: JudgementParams) -> list[str]:
    hits = momentum_signals(f, params)
    missing = [s.value for s in MomentumSignal if s not in hits]
    gate = {True: "걸림 (점수 최대 4점)", False: "통과"}.get(
        trend_gate(f, params), "판정 불가(재료 없음)"
    )
    heat = {True: "해당", False: "아님"}.get(
        overheated(f, params), "판정 불가(재료 없음)"
    )
    return [
        f"모멘텀 신호(서버 판정 {len(hits)}개): "
        f"{', '.join(s.value for s in hits) or '없음'}"
        f" — 해당 없음: {', '.join(missing) or '없음'}",
        f"추세 게이트: {gate} · 과열: {heat}",
        "근거 상태: "
        + " · ".join(
            f"{label} {_status(f, key)}" for key, label in STATUS_LABELS.items()
        ),
    ]


def render_facts(
    facts: JudgementFacts | None,
    sector: SectorInfo | None,
    params: JudgementParams,
    *,
    include_f2: bool = False,
    include_f13: bool = False,
) -> str:
    """섹션·전략·요약·판단 공통 — 서버가 계산한 사실만 (기준표 없음).

    include_f2 — ma-industry-f2 §4.2: live 모드 매수 판단에만 F2 서버 판정 줄.
    include_f13 — ma-server-f1-f3 §2.1: live 모드 매수 판단에만 F1·F3 서버 판정 줄.
    """
    head = "[판단 사실 — 서버 계산. 그대로 인용하고 다시 계산하지 않는다]"
    if facts is None:
        return f"{head}\n판단 사실: 데이터 없음"
    lines = [
        *_price_lines(facts),
        _flow_line(facts),
        _sector_line(facts, sector),
        *_signal_lines(facts, params),
    ]
    if include_f2 and facts.health is not None:
        lines.append(f2_line(facts.health, params))
    if include_f13 and facts.earnings is not None:
        lines += f13_lines(facts.earnings, params)
    return "\n".join([head, *lines])


def f2_line(health: FinancialHealth, params: JudgementParams) -> str:
    f2 = server_f2(health, params.max_debt_ratio_pct)
    tail = "" if health.financial else f" · {health.basis}"
    return f"F2 재무 건전성(서버 판정): {f2.result} — {f2.reason}{tail}"


def f13_lines(earnings: EarningsFacts, params: JudgementParams) -> list[str]:
    f1 = server_f1(earnings)
    f3 = server_f3(earnings, params.min_roe_pct)
    return [
        f"F1 수익성(서버 판정): {f1.result} — {f1.reason}",
        f"F3 성장성(서버 판정): {f3.result} — {f3.reason}",
    ]


def _conditions(setting: MarketAnalysisSetting, regime: Regime) -> str:
    score = setting.min_score_by_regime.get(regime.value, 10)
    momentum = setting.min_momentum_by_regime.get(regime.value, 0)
    limits = setting.price_limits(regime.value)  # ma-regime-price-limits §5.2
    ratio = int(setting.max_sector_ratio * 100)
    return (
        f"진입 조건(모두 충족): 점수 ≥ {score} · 모멘텀 신호 ≥ {momentum} · "
        f"손익비 ≥ {limits.min_rr} · "
        f"손절폭 {setting.min_stop_pct}~{limits.max_stop_pct}% · 추세 게이트 통과 · "
        f"같은 섹터 최대 {setting.max_same_sector}종목"
        f"(보유 {setting.sector_ratio_min_positions}종목부터 한 섹터 {ratio}% 이하)"
    )


def _holding_line(
    sector: SectorInfo | None,
    held: Sequence[str | None],
    setting: MarketAnalysisSetting,
) -> str:
    if sector is None or sector.name is None:
        return "섹터: 미확인 — 섹터 한도를 적용하지 않음"
    # Design Ref: sector-broad-overlap §4.2 — 한도·gate 기록과 같은 겹침 수
    overlap = overlapping_holdings(sector.name, held)
    line = (
        f"섹터 보유: {sector.name} {sum(overlap.values())}/"
        f"{setting.max_same_sector}종목"
    )
    if set(overlap) - {sector.name}:
        parts = ", ".join(f"{name} {count}" for name, count in overlap.items())
        line += f" (상·하위 업종 포함: {parts})"
    return line


def render_criteria(
    setting: MarketAnalysisSetting,
    regime: Regime,
    facts: JudgementFacts | None,
    sector: SectorInfo | None,
    *,
    held: Sequence[str | None],
    params: JudgementParams,
) -> str:
    """매수 판단 참고 자료 맨 앞 블록 (§5.1)."""
    label = REGIME_LABELS.get(regime.value, regime.value)
    return "\n\n".join(
        [
            "[판단 기준 — 서버 설정값. 아래 값을 바꾸거나 다시 계산하지 않는다]\n"
            f"현재 체제: {label}({regime.value})\n{_conditions(setting, regime)}",
            RUBRIC,
            render_facts(
                facts,
                sector,
                params,
                include_f2=setting.industry_f2_mode == F2Mode.LIVE,
                include_f13=setting.fundamental_server_mode == F2Mode.LIVE,
            )
            + "\n"
            + _holding_line(sector, held, setting),
        ]
    )
