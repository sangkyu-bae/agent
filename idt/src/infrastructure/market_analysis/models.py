"""SQLAlchemy ORM 모델: ma_* (V100·V102·V106·V108·V122).

Design Ref: stock-analysis-agents §3.3. 컬럼·COMMENT 는 마이그레이션과 같게 둔다
(tests/infrastructure/market_analysis/test_models_match_migration.py 가 대조한다).
플랫폼 테이블에는 FK 를 걸지 않는다 — 모듈을 떼어낼 때 테이블만 옮긴다.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.persistence.models.base import Base

_ID = BigInteger().with_variant(Integer, "sqlite")
_MEDIUM = Text().with_variant(MEDIUMTEXT(), "mysql")
_PRICE = Numeric(14, 2)
_COST = Numeric(12, 6)


def _pk(comment: str) -> Any:
    return mapped_column(_ID, primary_key=True, autoincrement=True, comment=comment)


def _pct(comment: str) -> Any:
    return mapped_column(Numeric(12, 4), nullable=True, comment=comment)


class MaSettingModel(Base):
    __tablename__ = "ma_setting"
    __table_args__ = {"comment": "시장 분석 모듈 설정 (단일 행)"}

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="설정 행 ID (항상 1)"
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, comment="자동 분석 스위치"
    )
    round_times: Mapped[list] = mapped_column(
        JSON, nullable=False, comment="회차 시각 목록 (KST HH:MM)"
    )
    max_per_round: Mapped[int] = mapped_column(
        Integer, nullable=False, default=20, comment="회차당 최대 분석 종목 수"
    )
    max_per_day: Mapped[int] = mapped_column(
        Integer, nullable=False, default=50, comment="하루 최대 분석 종목 수"
    )
    max_concurrent_stocks: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2, comment="동시 분석 종목 수"
    )
    max_concurrent_runs: Mapped[int] = mapped_column(
        Integer, nullable=False, default=4, comment="동시 에이전트 실행 수"
    )
    signal_rules: Mapped[list] = mapped_column(
        JSON, nullable=False, comment="분석 대상으로 삼을 신호 규칙 목록"
    )
    rule_params: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="신호 규칙 파라미터 (scan_signals rule_params)"
    )
    ranking_kinds: Mapped[list] = mapped_column(
        JSON, nullable=False, comment="후보 수집에 쓰는 순위 종류"
    )
    ranking_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, comment="순위 종류별 후보 수"
    )
    condition_seqs: Mapped[list] = mapped_column(
        JSON, nullable=False, comment="HTS 조건검색 seq 목록"
    )
    intraday_entry_allowed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, comment="장중 회차 진입 허용"
    )
    slot_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=10, comment="가상 계좌 슬롯 수"
    )
    min_score_by_regime: Mapped[dict] = mapped_column(
        JSON, nullable=False, comment="시장 체제별 최소 매수 점수"
    )
    min_rr: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, comment="최소 손익비"
    )
    max_stop_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, comment="최대 손절폭 (%)"
    )
    min_stop_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, comment="최소 손절폭 (%)"
    )
    max_principles: Mapped[int] = mapped_column(
        Integer, nullable=False, default=10, comment="판단에 넣을 활성 원칙 최대 수"
    )
    principle_auto_activate: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, comment="원칙 후보 자동 활성 여부"
    )
    run_as_user_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="에이전트 실행 신원 (사용자 ID)"
    )
    kis_server_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, comment="KIS MCP 서버 ID"
    )
    dart_server_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, comment="DART MCP 서버 ID"
    )
    perplexity_server_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, comment="Perplexity MCP 서버 ID"
    )
    # ma-judgement-criteria §3.3 (V106)
    max_same_sector: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, comment="같은 섹터 최대 보유 종목 수"
    )
    max_sector_ratio: Mapped[Decimal] = mapped_column(
        Numeric(4, 2),
        nullable=False,
        default=Decimal("0.30"),
        comment="한 섹터 최대 보유 비율 (0~1)",
    )
    sector_ratio_min_positions: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=4,
        comment="섹터 비율 검사를 시작하는 보유 종목 수",
    )
    min_momentum_by_regime: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="체제별 최소 모멘텀 신호 수 (NULL이면 기본값)"
    )
    judgement_params: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="모멘텀 신호·추세 게이트 임계값 (NULL이면 기본값)"
    )
    trail_activation_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("5.00"),
        comment="트레일링 활성 수익률 (%)",
    )
    trail_pct_bull: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("8.00"),
        comment="상승 체제 고점 대비 허용 하락 (%)",
    )
    trail_pct_other: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("5.00"),
        comment="그 외 체제 고점 대비 허용 하락 (%)",
    )
    trend_exit_down_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, comment="추세 약화 청산 연속 하락 일수"
    )
    late_exit_time: Mapped[str] = mapped_column(
        String(5),
        nullable=False,
        default="14:00",
        comment="트레일링·추세 청산을 허용하는 회차 시각 (KST HH:MM)",
    )
    # macro-sector-brief §3.4 (V108)
    macro_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="시장 브리프 보정 모드 off|shadow|live",
    )
    macro_bars: Mapped[int] = mapped_column(
        Integer, nullable=False, default=20, comment="업종 강도 계산 봉 수"
    )
    macro_top_n: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        comment="시장별 강도 상위 업종 수 (+1 후보)",
    )
    macro_bottom_n: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, comment="시장별 강도 하위 업종 수 (-1)"
    )
    macro_basis: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="median",
        comment="업종 강도 순위 기준 market|median",
    )
    # ma-industry-f2 §3.5 (V110)
    industry_f2_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="재무 건전성(F2) 서버 판정 모드 off|shadow|live",
    )
    # ma-reentry-guard §3.3 (V111)
    reentry_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="손실 청산 후 재진입 냉각 모드 off|shadow|live",
    )
    # ma-fundamental-gate §3.3 (V112)
    fundamental_gate_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="약세장 재무 미달 진입 게이트 모드 off|shadow|live",
    )
    # ma-journal-recall §3.3 (V113)
    journal_recall_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="매매일지 비슷한 과거 거래 주입 모드 off|shadow|on",
    )
    # ma-correlation-guard §3.3 (V114)
    correlation_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="보유 종목 가격 동반 등락 게이트 모드 off|shadow|live",
    )
    # ma-distribution-days §3.3 (V115)
    distribution_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="시장 지수 분산일 진입 게이트 모드 off|shadow|live",
    )
    # ma-server-f1-f3 §3.4 (V117)
    fundamental_server_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="재무 확인 F1·F3 서버 판정 모드 off|shadow|live",
    )
    # ma-position-sizing §3.3 (V118)
    position_sizing_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="진입 비중 축소 모드 off|shadow|live",
    )
    reduced_slot_weight: Mapped[Decimal] = mapped_column(
        Numeric(3, 2),
        nullable=False,
        default=Decimal("0.50"),
        comment="축소 조건 진입 비중(슬롯 단위)",
    )
    sizing_score_margin: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="경계 점수 여유(최소 점수+여유 이하이면 축소)",
    )
    # ma-extra-confirmation §3.3 (V119)
    extra_confirmation_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="약세 체제 추가 확인 모드 off|shadow|live",
    )
    extra_confirmation_by_regime: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        comment=(
            "체제별 필요 확인 요소 수 {체제: 0~2} (NULL이면 기본값 bear·strong_bear 1)"
        ),
    )
    # ma-missing-price-levels §3.4 (V123)
    level_candidates_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="가격 후보 모드 off|shadow|live",
    )
    # ma-high-position §3.3 (V125)
    high_position_mode: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="shadow",
        comment="고점 대비 위치 모드 off|shadow|live",
    )
    high_position_by_regime: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        comment=(
            "체제별 고점 대비 최소 비율(%) {체제: 값} "
            "(NULL이면 기본값, 없는 체제는 판정 안 함)"
        ),
    )
    # ma-regime-price-limits §3.2 (V116)
    min_rr_by_regime: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        comment="체제별 최소 손익비 덮어쓰기 {체제: 값} (없는 체제는 min_rr)",
    )
    max_stop_pct_by_regime: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        comment="체제별 최대 손절폭(%) 덮어쓰기 {체제: 값} (없는 체제는 max_stop_pct)",
    )
    updated_by: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="마지막 수정자 (사용자 ID)"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="수정 시각 (UTC)"
    )


class MaRoleAgentModel(Base):
    __tablename__ = "ma_role_agent"
    __table_args__ = {"comment": "시장 분석 역할별 담당 에이전트"}

    role: Mapped[str] = mapped_column(
        String(32), primary_key=True, comment="역할 (section_technical 등 11종)"
    )
    agent_id: Mapped[str] = mapped_column(
        String(36), nullable=False, comment="매핑한 빌더 에이전트 ID"
    )
    updated_by: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="마지막 수정자 (사용자 ID)"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="수정 시각 (UTC)"
    )


class MaRoundModel(Base):
    __tablename__ = "ma_round"
    __table_args__ = (
        UniqueConstraint("trade_date", "slot", "run_trigger", name="uq_ma_round_slot"),
        Index("ix_ma_round_status", "status"),
        {"comment": "시장 분석 회차 (UNIQUE 로 다중 인스턴스 1회 실행 보장)"},
    )

    id: Mapped[int] = _pk("회차 ID")
    trade_date: Mapped[date] = mapped_column(
        Date, nullable=False, comment="거래일 (KST)"
    )
    slot: Mapped[str] = mapped_column(
        String(5), nullable=False, comment="회차 시각 (KST HH:MM)"
    )
    kind: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="intraday|close"
    )
    run_trigger: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="auto|manual"
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="running|done|skipped|failed|abandoned"
    )
    skip_reason: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="건너뜀 사유 (DISABLED·WEEKEND·HOLIDAY·BUSY)"
    )
    candidates: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="수집한 후보 종목 수"
    )
    signaled: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="신호가 난 종목 수"
    )
    analyzed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="분석 완료 종목 수"
    )
    over_cap: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="상한 초과로 분석하지 않은 종목 수"
    )
    failed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="분석 실패 종목 수"
    )
    total_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="회차 토큰 합계"
    )
    total_cost_usd: Mapped[Decimal] = mapped_column(
        _COST, nullable=False, default=Decimal("0"), comment="회차 비용 합계 (USD)"
    )
    error: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="회차 실패 사유"
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="시작 시각 (UTC)"
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="종료 시각 (UTC)"
    )


class MaRoundItemModel(Base):
    __tablename__ = "ma_round_item"
    __table_args__ = (
        Index("ix_ma_round_item_round", "round_id"),
        Index("ix_ma_round_item_symbol", "symbol", "created_at"),
        {"comment": "시장 분석 회차별 종목 처리 결과"},
    )

    id: Mapped[int] = _pk("회차 종목 ID")
    round_id: Mapped[int] = mapped_column(
        _ID,
        ForeignKey("ma_round.id", ondelete="CASCADE"),
        nullable=False,
        comment="회차 ID",
    )
    symbol: Mapped[str] = mapped_column(String(16), nullable=False, comment="종목 코드")
    name: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="종목명"
    )
    signals: Mapped[list] = mapped_column(
        JSON, nullable=False, comment="발생한 신호 (규칙명과 값)"
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="queued|analyzing|done|failed|over_cap|duplicate|held",
    )
    volume: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True, comment="선별 때 쓴 순위 거래량 (모르면 NULL)"
    )
    error: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="실패 사유"
    )
    report_id: Mapped[int | None] = mapped_column(
        _ID, nullable=True, comment="생성된 리포트 ID"
    )
    tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="종목 토큰 합계"
    )
    cost_usd: Mapped[Decimal] = mapped_column(
        _COST, nullable=False, default=Decimal("0"), comment="종목 비용 합계 (USD)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="생성 시각 (UTC)"
    )


class MaReportModel(Base):
    __tablename__ = "ma_report"
    __table_args__ = (
        Index("ix_ma_report_date", "trade_date"),
        Index("ix_ma_report_symbol", "symbol"),
        {"comment": "시장 분석 종목 리포트"},
    )

    id: Mapped[int] = _pk("리포트 ID")
    symbol: Mapped[str] = mapped_column(String(16), nullable=False, comment="종목 코드")
    name: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="종목명"
    )
    trade_date: Mapped[date] = mapped_column(
        Date, nullable=False, comment="거래일 (KST)"
    )
    round_id: Mapped[int | None] = mapped_column(
        _ID, nullable=True, comment="만든 회차 ID"
    )
    provisional: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, comment="미확정 봉 기반 여부"
    )
    signals: Mapped[list] = mapped_column(
        JSON, nullable=False, comment="분석 계기가 된 신호"
    )
    header_facts: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="머리 사실 (도구 결과에서 결정론 렌더)"
    )
    strategy: Mapped[str | None] = mapped_column(
        _MEDIUM, nullable=True, comment="투자 시나리오·리스크 본문"
    )
    summary: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="핵심 요약"
    )
    regime: Mapped[str | None] = mapped_column(
        String(16), nullable=True, comment="분석 시점 시장 체제"
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="running|done|partial|failed"
    )
    tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="리포트 토큰 합계"
    )
    cost_usd: Mapped[Decimal] = mapped_column(
        _COST, nullable=False, default=Decimal("0"), comment="리포트 비용 합계 (USD)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="생성 시각 (UTC)"
    )


class MaReportSectionModel(Base):
    __tablename__ = "ma_report_section"
    __table_args__ = (
        UniqueConstraint("report_id", "role", name="uq_ma_report_section"),
        {"comment": "시장 분석 리포트 섹션"},
    )

    id: Mapped[int] = _pk("섹션 ID")
    report_id: Mapped[int] = mapped_column(
        _ID,
        ForeignKey("ma_report.id", ondelete="CASCADE"),
        nullable=False,
        comment="리포트 ID",
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False, comment="섹션 역할")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="done|failed|empty"
    )
    content: Mapped[str | None] = mapped_column(
        _MEDIUM, nullable=True, comment="섹션 본문 (Markdown)"
    )
    run_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, comment="에이전트 실행 ID (ai_run)"
    )
    tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="섹션 토큰"
    )
    cost_usd: Mapped[Decimal] = mapped_column(
        _COST, nullable=False, default=Decimal("0"), comment="섹션 비용 (USD)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="생성 시각 (UTC)"
    )


class MaEvidenceModel(Base):
    __tablename__ = "ma_evidence"
    __table_args__ = (
        Index("ix_ma_evidence_report", "report_id"),
        {"comment": "시장 분석 리포트 근거 (prefetch 도구 결과)"},
    )

    id: Mapped[int] = _pk("근거 ID")
    report_id: Mapped[int] = mapped_column(
        _ID,
        ForeignKey("ma_report.id", ondelete="CASCADE"),
        nullable=False,
        comment="리포트 ID",
    )
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="kis|dart|tavily|perplexity"
    )
    tool: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="호출한 도구 이름"
    )
    args: Mapped[dict] = mapped_column(JSON, nullable=False, comment="도구 인자")
    payload: Mapped[str | None] = mapped_column(
        _MEDIUM, nullable=True, comment="도구 결과 원문"
    )
    is_error: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, comment="도구 오류 여부"
    )
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="조회 시각 (UTC)"
    )


class MaDecisionModel(Base):
    __tablename__ = "ma_decision"
    __table_args__ = (
        Index("ix_ma_decision_kind", "kind", "decision", "created_at"),
        Index("ix_ma_decision_symbol", "symbol"),
        {"comment": "시장 분석 매수·매도 판단 (매수 보류는 관심종목)"},
    )

    id: Mapped[int] = _pk("판단 ID")
    kind: Mapped[str] = mapped_column(String(8), nullable=False, comment="buy|sell")
    symbol: Mapped[str] = mapped_column(String(16), nullable=False, comment="종목 코드")
    name: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="종목명"
    )
    report_id: Mapped[int | None] = mapped_column(
        _ID, nullable=True, comment="근거 리포트 ID (매수 판단)"
    )
    position_id: Mapped[int | None] = mapped_column(
        _ID, nullable=True, comment="대상 포지션 ID (매도 판단·진입 결과)"
    )
    score: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="매수 점수 (1~10)"
    )
    decision: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="enter|skip|hold|sell|adjust"
    )
    target_price: Mapped[Decimal | None] = mapped_column(
        _PRICE, nullable=True, comment="목표가"
    )
    stop_loss: Mapped[Decimal | None] = mapped_column(
        _PRICE, nullable=True, comment="손절가"
    )
    investment_period: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="투자 기간 (단기·중기·장기)"
    )
    sector: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="섹터"
    )
    sector_code: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="업종 지수 코드 (KIS)"
    )
    confidence: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="확신도 (1~10, 매도 판단)"
    )
    rationale: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="판단 근거"
    )
    skip_reason: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="보류 사유 (게이트 사유 포함)"
    )
    gate: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="결정론 게이트 결과"
    )
    principles_used: Mapped[list | None] = mapped_column(
        JSON, nullable=True, comment="판단에 넣은 원칙 ID 목록"
    )
    price_at_decision: Mapped[Decimal | None] = mapped_column(
        _PRICE, nullable=True, comment="판단 시점 현재가"
    )
    regime: Mapped[str | None] = mapped_column(
        String(16), nullable=True, comment="판단 시점 시장 체제"
    )
    provisional: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, comment="미확정 봉 기반 여부"
    )
    run_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, comment="에이전트 실행 ID (ai_run)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="판단 시각 (UTC)"
    )


class MaPositionModel(Base):
    __tablename__ = "ma_position"
    __table_args__ = (
        Index("ix_ma_position_status", "status"),
        Index("ix_ma_position_symbol", "symbol"),
        {"comment": "시장 분석 가상 계좌 포지션"},
    )

    id: Mapped[int] = _pk("포지션 ID")
    symbol: Mapped[str] = mapped_column(String(16), nullable=False, comment="종목 코드")
    name: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="종목명"
    )
    sector: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="섹터"
    )
    status: Mapped[str] = mapped_column(
        String(8), nullable=False, comment="open|closed"
    )
    slot_weight: Mapped[Decimal] = mapped_column(
        Numeric(4, 3),
        nullable=False,
        default=Decimal("1.000"),
        comment="사용 슬롯 비중",
    )
    entry_price: Mapped[Decimal] = mapped_column(
        _PRICE, nullable=False, comment="진입가"
    )
    entry_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="진입 시각 (UTC)"
    )
    target_price: Mapped[Decimal] = mapped_column(
        _PRICE, nullable=False, comment="현재 목표가"
    )
    stop_loss: Mapped[Decimal] = mapped_column(
        _PRICE, nullable=False, comment="현재 손절가"
    )
    exit_price: Mapped[Decimal | None] = mapped_column(
        _PRICE, nullable=True, comment="청산가"
    )
    exit_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="청산 시각 (UTC)"
    )
    exit_reason: Mapped[str | None] = mapped_column(
        String(16), nullable=True, comment="target|stop|judge|trail|trend"
    )
    profit_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 4), nullable=True, comment="실현 수익률 (%)"
    )
    holding_days: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="보유 일수"
    )
    buy_decision_id: Mapped[int | None] = mapped_column(
        _ID, nullable=True, comment="진입 근거 매수 판단 ID"
    )
    sector_code: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="업종 지수 코드 (KIS)"
    )
    sector_source: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="섹터 출처 kis|dart"
    )
    peak_price: Mapped[Decimal | None] = mapped_column(
        _PRICE, nullable=True, comment="진입 후 최고가 (트레일링 기준)"
    )
    target_hit_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
        comment="목표가 첫 도달 시각 (UTC, 마일스톤·청산 아님)",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="생성 시각 (UTC)"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="수정 시각 (UTC)"
    )


class MaMarketRegimeModel(Base):
    __tablename__ = "ma_market_regime"
    __table_args__ = {"comment": "시장 분석 일자별 시장 체제"}

    trade_date: Mapped[date] = mapped_column(
        Date, primary_key=True, comment="거래일 (KST)"
    )
    kospi_close: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True, comment="KOSPI 종가"
    )
    kosdaq_close: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True, comment="KOSDAQ 종가"
    )
    kospi_ma20: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True, comment="KOSPI 20일 이평"
    )
    kospi_ma60: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True, comment="KOSPI 60일 이평"
    )
    regime: Mapped[str] = mapped_column(String(16), nullable=False, comment="시장 체제")
    basis: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="판정 근거 (20일 수익률·봉 수 등)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="계산 시각 (UTC)"
    )


class MaEquitySnapshotModel(Base):
    __tablename__ = "ma_equity_snapshot"
    __table_args__ = {"comment": "시장 분석 일자별 성과 스냅샷"}

    trade_date: Mapped[date] = mapped_column(
        Date, primary_key=True, comment="거래일 (KST)"
    )
    realized_cum_rate: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, comment="누적 실현 수익률 (%)"
    )
    open_positions: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="보유 종목 수"
    )
    used_slots: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, comment="사용 슬롯"
    )
    kospi_cum_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="KOSPI 누적 수익률 (%)"
    )
    kosdaq_cum_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="KOSDAQ 누적 수익률 (%)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="기록 시각 (UTC)"
    )


class MaJournalModel(Base):
    __tablename__ = "ma_journal"
    __table_args__ = (
        UniqueConstraint("position_id", name="uq_ma_journal_position"),
        {"comment": "시장 분석 청산 저널"},
    )

    id: Mapped[int] = _pk("저널 ID")
    position_id: Mapped[int] = mapped_column(
        _ID,
        ForeignKey("ma_position.id", ondelete="CASCADE"),
        nullable=False,
        comment="청산된 포지션 ID",
    )
    one_line: Mapped[str | None] = mapped_column(
        String(300), nullable=True, comment="한 줄 요약"
    )
    situation: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="상황 분석"
    )
    evaluation: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="판단 평가"
    )
    lessons: Mapped[list | None] = mapped_column(
        JSON, nullable=True, comment="교훈 목록"
    )
    tags: Mapped[list | None] = mapped_column(JSON, nullable=True, comment="패턴 태그")
    raw_answer: Mapped[str | None] = mapped_column(
        _MEDIUM, nullable=True, comment="구조화 실패 시 에이전트 원문"
    )
    run_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, comment="에이전트 실행 ID (ai_run)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="작성 시각 (UTC)"
    )


class MaPrincipleModel(Base):
    __tablename__ = "ma_principle"
    __table_args__ = (
        Index("ix_ma_principle_active", "is_active", "priority"),
        {"comment": "시장 분석 매매 원칙 (저널에서 생성)"},
    )

    id: Mapped[int] = _pk("원칙 ID")
    condition_text: Mapped[str] = mapped_column(
        String(500), nullable=False, comment="적용 조건"
    )
    action_text: Mapped[str] = mapped_column(
        String(500), nullable=False, comment="취할 행동"
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True, comment="근거")
    scope: Mapped[str] = mapped_column(
        String(8), nullable=False, comment="buy|sell|all"
    )
    priority: Mapped[str] = mapped_column(
        String(8), nullable=False, comment="high|medium|low"
    )
    confidence: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="확신도 (1~10)"
    )
    supporting_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, comment="근거 거래 수"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, comment="판단에 넣는지 여부"
    )
    source_journal_id: Mapped[int | None] = mapped_column(
        _ID, nullable=True, comment="출처 저널 ID"
    )
    updated_by: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="마지막 수정자 (사용자 ID)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="생성 시각 (UTC)"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="수정 시각 (UTC)"
    )


class MaIndexDailyModel(Base):
    """market-index-ytd-chart Design §3.3 — 확정 일봉만, (지수, 거래일) 덮어쓰기."""

    __tablename__ = "ma_index_daily"
    __table_args__ = {"comment": "시장 분석 지수 확정 일봉"}

    index_code: Mapped[str] = mapped_column(
        String(8), primary_key=True, comment="지수 (KOSPI·KOSDAQ)"
    )
    trade_date: Mapped[date] = mapped_column(
        Date, primary_key=True, comment="거래일 (KST)"
    )
    open_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, comment="시가"
    )
    high_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, comment="고가"
    )
    low_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, comment="저가"
    )
    close_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, comment="종가"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="적재 시각 (UTC)"
    )


class MaMarketBriefModel(Base):
    """macro-sector-brief §3.4 (V108) — 회차별 시장 브리프."""

    __tablename__ = "ma_market_brief"
    __table_args__ = (
        UniqueConstraint("round_id", name="uq_ma_market_brief_round"),
        Index("ix_ma_market_brief_date", "trade_date"),
        {"comment": "시장 분석 회차별 시장 브리프 (업종 강도 + 리스크·테마)"},
    )

    id: Mapped[int] = _pk("브리프 ID")
    round_id: Mapped[int] = mapped_column(
        _ID, nullable=False, comment="회차 ID (ma_round.id)"
    )
    trade_date: Mapped[date] = mapped_column(
        Date, nullable=False, comment="거래일 (KST)"
    )
    provisional: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, comment="장중 미확정 봉 기반 여부"
    )
    bars: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="강도 계산 봉 수"
    )
    basis: Mapped[str] = mapped_column(
        String(8), nullable=False, default="market", comment="순위 기준 market|median"
    )
    board_change: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="시장별 N봉 수익률 (kospi·kosdaq)"
    )
    strengths: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        comment=("업종 강도표 (시장·업종·코드·등락·시장 대비·중앙값 대비·순위·상태)"),
    )
    risk_events: Mapped[list | None] = mapped_column(
        JSON, nullable=True, comment="필터를 통과한 리스크 이벤트 목록"
    )
    themes: Mapped[list | None] = mapped_column(
        JSON, nullable=True, comment="필터를 통과한 수혜 테마 목록"
    )
    summary: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="브리프 요약 (에이전트 작성)"
    )
    llm_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        comment="LLM 보강 근거 상태 (OK·NOT_REQUESTED·SOURCE_UNAVAILABLE)",
    )
    research_status: Mapped[str] = mapped_column(
        String(24), nullable=False, comment="검색 근거 상태"
    )
    dropped: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="필터로 버린 항목 수"
    )
    research_text: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="브리프 검색 원문 (최대 12000자, high 리스크 검증 재현용)",
    )
    run_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, comment="에이전트 실행 ID (ai_run)"
    )
    tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="에이전트 사용 토큰"
    )
    cost_usd: Mapped[Decimal] = mapped_column(
        _COST,
        nullable=False,
        default=Decimal("0"),
        comment="에이전트 + 검색 추정 비용 (USD)",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="생성 시각 (UTC)"
    )


class MaDecisionOutcomeModel(Base):
    """ma-outcome-tracking §3.3 (V122) — 매수 판단 1건당 1행, 확정 일봉 기준."""

    __tablename__ = "ma_decision_outcome"
    __table_args__ = (
        Index("ix_ma_outcome_status", "status"),
        Index("ix_ma_outcome_symbol", "symbol", "base_date"),
        {"comment": "시장 분석 매수 판단 사후 성과"},
    )

    decision_id: Mapped[int] = mapped_column(
        _ID,
        primary_key=True,
        autoincrement=False,
        comment="판단 ID (ma_decision.id)",
    )
    symbol: Mapped[str] = mapped_column(String(16), nullable=False, comment="종목 코드")
    base_date: Mapped[date] = mapped_column(
        Date, nullable=False, comment="기준 거래일 D0 (KST)"
    )
    base_price: Mapped[Decimal] = mapped_column(
        _PRICE, nullable=False, comment="판단가 (보정 전)"
    )
    board: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="시장 kospi|kosdaq (모르면 NULL)"
    )
    raw_close: Mapped[Decimal | None] = mapped_column(
        _PRICE, nullable=True, comment="D0 원주가 종가 (첫 측정 때 고정)"
    )
    adjust_factor: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
        default=Decimal("1"),
        comment="수정주가 보정 비율",
    )
    last_day: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="반영한 마지막 확정 거래일"
    )
    state_5: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="5거래일 상태 ok|halted (NULL 은 대기)"
    )
    ret_5: Mapped[Decimal | None] = _pct("5거래일 수익률 (%)")
    excess_5: Mapped[Decimal | None] = _pct("5거래일 지수 대비 (%p)")
    high_5: Mapped[Decimal | None] = _pct("5거래일 기간 최고 (%)")
    low_5: Mapped[Decimal | None] = _pct("5거래일 기간 최저 (%)")
    state_10: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="10거래일 상태 ok|halted (NULL 은 대기)"
    )
    ret_10: Mapped[Decimal | None] = _pct("10거래일 수익률 (%)")
    excess_10: Mapped[Decimal | None] = _pct("10거래일 지수 대비 (%p)")
    high_10: Mapped[Decimal | None] = _pct("10거래일 기간 최고 (%)")
    low_10: Mapped[Decimal | None] = _pct("10거래일 기간 최저 (%)")
    state_20: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="20거래일 상태 ok|halted (NULL 은 대기)"
    )
    ret_20: Mapped[Decimal | None] = _pct("20거래일 수익률 (%)")
    excess_20: Mapped[Decimal | None] = _pct("20거래일 지수 대비 (%p)")
    high_20: Mapped[Decimal | None] = _pct("20거래일 기간 최고 (%)")
    low_20: Mapped[Decimal | None] = _pct("20거래일 기간 최저 (%)")
    reach: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="먼저 닿은 쪽 target|stop|both|none"
    )
    reach_date: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="닿은 거래일"
    )
    # ma-level-fill-outcome §3.3 (V124) — 판단 값과 따로 둔다
    fill_target: Mapped[Decimal | None] = mapped_column(
        _PRICE, nullable=True, comment="서버가 채웠을 목표가 (채우지 않았으면 NULL)"
    )
    fill_stop: Mapped[Decimal | None] = mapped_column(
        _PRICE, nullable=True, comment="서버가 채웠을 손절가 (채우지 않았으면 NULL)"
    )
    fill_source: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="채움 값 출처 gate|backfill"
    )
    fill_price_ok: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True, comment="채운 값이 가격 조건을 통과했는가"
    )
    fill_reach: Mapped[str | None] = mapped_column(
        String(8),
        nullable=True,
        comment="채운 가격 기준 먼저 닿은 쪽 target|stop|both|none",
    )
    fill_reach_date: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="채운 가격 기준 닿은 거래일"
    )
    fill_last_day: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="채움 측정이 반영한 최근 거래일"
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="tracking|done|excluded"
    )
    status_reason: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="제외 사유 코드"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="생성 시각 (UTC)"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="갱신 시각 (UTC)"
    )


class MaOutcomeRunModel(Base):
    """ma-outcome-tracking §3.4 (V122) — 갱신 실행 기록과 선점."""

    __tablename__ = "ma_outcome_run"
    __table_args__ = (
        UniqueConstraint("auto_date", name="uq_ma_outcome_run_auto"),
        UniqueConstraint("active_key", name="uq_ma_outcome_run_active"),
        {"comment": "시장 분석 사후 성과 갱신 실행 기록"},
    )

    id: Mapped[int] = _pk("실행 ID")
    run_trigger: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="auto|manual"
    )
    auto_date: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="자동 실행 날짜 (KST · 하루 1회 보장)"
    )
    active_key: Mapped[str | None] = mapped_column(
        String(8), nullable=True, comment="실행 중이면 active (동시 실행 차단)"
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="running|done|partial|failed|abandoned"
    )
    last_day: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="반영한 마지막 확정 거래일"
    )
    targets: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="대상 판단 수"
    )
    saved: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="저장한 판단 수"
    )
    failures: Mapped[list | None] = mapped_column(
        JSON, nullable=True, comment="실패 종목과 사유 코드"
    )
    error: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="실행 전체 실패 코드"
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="시작 시각 (UTC)"
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="종료 시각 (UTC)"
    )
