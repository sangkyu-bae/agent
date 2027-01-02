"""시장 분석 라우터: /api/v1/market-analysis/*.

Design Ref: stock-analysis-agents §5.1, §5.3, DD10. MARKET_ANALYSIS_ENABLED=true 일 때만
등록된다(market_analysis_di). 다른 경로는
require_view / require_manage 를 의존성으로 건다.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from enum import IntEnum
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from src.application.market_analysis.access import (
    GetAccessUseCase,
    MarketAnalysisForbiddenError,
)
from src.application.market_analysis.commands import (
    InvalidSettingError,
    RoleAgentInvalidError,
    RoleAgentNotFoundError,
    RoundBusyError,
)
from src.application.market_analysis.default_prompts import ROLE_NAMES
from src.application.market_analysis.outcome_scheduler import OutcomeBusyError
from src.application.market_analysis.principles import (
    InvalidPriorityError,
    PrincipleNotFoundError,
)
from src.domain.auth.entities import User
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import AgentRole, RoundKind
from src.interfaces.dependencies.auth import get_current_user

router = APIRouter(prefix="/api/v1/market-analysis", tags=["market-analysis"])


class AccessResponse(BaseModel):
    enabled: bool
    can_view: bool
    can_manage: bool


def get_access_use_case() -> GetAccessUseCase:
    """market_analysis_di 가 요청 세션 스코프 팩토리로 덮어쓴다."""
    raise NotImplementedError("market_analysis is not wired")


def _forbidden() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"code": "MA_FORBIDDEN", "message": "시장 분석 권한이 없습니다."},
    )


async def _require(level: str, user: User, uc: GetAccessUseCase) -> User:
    try:
        await uc.require(
            user_id=int(user.id),
            role=user.role.value,
            level=level,
            request_id=str(uuid.uuid4()),
        )
    except MarketAnalysisForbiddenError:
        raise _forbidden() from None
    return user


async def require_view(
    current_user: User = Depends(get_current_user),
    uc: GetAccessUseCase = Depends(get_access_use_case),
) -> User:
    return await _require("view", current_user, uc)


async def require_manage(
    current_user: User = Depends(get_current_user),
    uc: GetAccessUseCase = Depends(get_access_use_case),
) -> User:
    return await _require("manage", current_user, uc)


@router.get("/access", response_model=AccessResponse)
async def get_access(
    current_user: User = Depends(get_current_user),
    uc: GetAccessUseCase = Depends(get_access_use_case),
) -> AccessResponse:
    """메뉴 노출 판단 — 권한이 없어도 200 으로 can_view=false 를 돌려준다."""
    decision = await uc.execute(
        user_id=int(current_user.id),
        role=current_user.role.value,
        request_id=str(uuid.uuid4()),
    )
    return AccessResponse(
        enabled=decision.enabled,
        can_view=decision.can_view,
        can_manage=decision.can_manage,
    )


# ── module-8: 조회 · 설정 · 운영 (Design §5.1~5.3) ──────────────────────────────
# 조회 응답 형태는 application.queries / infrastructure.query_repository 가 정한다
# (테스트로 고정). 프론트 타입은 module-9 에서 같은 형태로 만든다.


def get_market_analysis_api() -> Any:
    """market_analysis_di 가 런타임 서비스 묶음으로 덮어쓴다."""
    raise NotImplementedError("market_analysis is not wired")


def _rid() -> str:
    return str(uuid.uuid4())


def _error(status_code: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(
        status_code=status_code, detail={"code": code, "message": message, **extra}
    )


def _api(api: Any) -> Any:
    if api is None:
        raise _error(503, "MA_UNAVAILABLE", "시장 분석 실행기를 준비하지 못했습니다.")
    return api


def _not_found(what: str) -> HTTPException:
    return _error(404, "MA_NOT_FOUND", f"{what}을(를) 찾을 수 없습니다.")


def _found(value: dict[str, Any] | None, what: str) -> dict[str, Any]:
    if value is None:
        raise _not_found(what)
    return value


_DEFAULTS = MarketAnalysisSetting.defaults()


class _Horizon(IntEnum):
    """ma-outcome-tracking §3.1 HORIZONS — 쿼리 문자열을 숫자로 받아 검증한다."""

    D5 = 5
    D10 = 10
    D20 = 20


class SettingsBody(BaseModel):
    # 하위 호환용으로 받기만 하고 무시한다 — 스위치는 PUT /settings/enabled 만 (G9)
    enabled: bool | None = None
    round_times: list[str]
    max_per_round: int
    max_per_day: int
    max_concurrent_stocks: int
    max_concurrent_runs: int
    signal_rules: list[str]
    rule_params: dict[str, Any] | None = None
    ranking_kinds: list[str]
    ranking_limit: int
    condition_seqs: list[str] = Field(default_factory=list)
    intraday_entry_allowed: bool = True
    slot_count: int
    min_score_by_regime: dict[str, int]
    min_rr: Decimal
    max_stop_pct: Decimal
    min_stop_pct: Decimal
    # ma-regime-price-limits §4.1 — 체제별 덮어쓰기, 빠지면 없음
    min_rr_by_regime: dict[str, Decimal] = Field(default_factory=dict)
    max_stop_pct_by_regime: dict[str, Decimal] = Field(default_factory=dict)
    max_principles: int
    principle_auto_activate: bool = False
    run_as_user_id: str | None = None
    kis_server_id: str | None = None
    dart_server_id: str | None = None
    perplexity_server_id: str | None = None
    # ma-judgement-criteria §3.2 — 빠지면 기본값 (이전 화면과 호환)
    max_same_sector: int = _DEFAULTS.max_same_sector
    max_sector_ratio: Decimal = _DEFAULTS.max_sector_ratio
    sector_ratio_min_positions: int = _DEFAULTS.sector_ratio_min_positions
    min_momentum_by_regime: dict[str, int] = Field(
        default_factory=lambda: dict(_DEFAULTS.min_momentum_by_regime)
    )
    judgement_params: dict[str, Any] | None = None
    trail_activation_pct: Decimal = _DEFAULTS.trail_activation_pct
    trail_pct_bull: Decimal = _DEFAULTS.trail_pct_bull
    trail_pct_other: Decimal = _DEFAULTS.trail_pct_other
    trend_exit_down_days: int = _DEFAULTS.trend_exit_down_days
    late_exit_time: str = _DEFAULTS.late_exit_time
    # macro-sector-brief §4.2 — 빠지면 기본값 (이전 화면과 호환)
    macro_mode: str = _DEFAULTS.macro_mode
    macro_bars: int = _DEFAULTS.macro_bars
    macro_top_n: int = _DEFAULTS.macro_top_n
    macro_bottom_n: int = _DEFAULTS.macro_bottom_n
    macro_basis: str = _DEFAULTS.macro_basis
    # ma-industry-f2 §5 — 재무 건전성(F2) 서버 판정 모드
    industry_f2_mode: Literal["off", "shadow", "live"] = "shadow"
    # ma-reentry-guard §4 — 손실 청산 후 재진입 냉각 모드
    reentry_mode: Literal["off", "shadow", "live"] = "shadow"
    # ma-fundamental-gate §4 — 약세장 재무 미달 게이트 모드
    fundamental_gate_mode: Literal["off", "shadow", "live"] = "shadow"
    # ma-journal-recall §4 — 비슷한 과거 거래 주입 모드 (on, live 아님)
    journal_recall_mode: Literal["off", "shadow", "on"] = "shadow"
    # ma-correlation-guard §4
    correlation_mode: Literal["off", "shadow", "live"] = "shadow"
    # ma-distribution-days §4
    distribution_mode: Literal["off", "shadow", "live"] = "shadow"
    # ma-server-f1-f3 §4 — F1·F3 서버 판정
    fundamental_server_mode: Literal["off", "shadow", "live"] = "shadow"
    # ma-position-sizing §4.2 — 진입 비중 축소
    position_sizing_mode: Literal["off", "shadow", "live"] = "shadow"
    reduced_slot_weight: Decimal = _DEFAULTS.reduced_slot_weight
    sizing_score_margin: int = _DEFAULTS.sizing_score_margin
    # ma-extra-confirmation §4 — 약세 체제 추가 확인
    extra_confirmation_mode: Literal["off", "shadow", "live"] = "shadow"
    extra_confirmation_by_regime: dict[str, int] = Field(
        default_factory=lambda: dict(_DEFAULTS.extra_confirmation_by_regime)
    )
    # ma-missing-price-levels §4.2 — 서버 가격 후보
    level_candidates_mode: Literal["off", "shadow", "live"] = "shadow"
    # ma-high-position §4 — 고점 대비 위치. {} 는 모든 체제에서 판정 안 함
    high_position_mode: Literal["off", "shadow", "live"] = "shadow"
    high_position_by_regime: dict[str, Decimal] = Field(
        default_factory=lambda: dict(_DEFAULTS.high_position_by_regime)
    )

    def to_setting(self) -> MarketAnalysisSetting:
        return MarketAnalysisSetting(
            enabled=False,  # 유스케이스가 현재 스위치 값으로 바꾼다
            round_times=tuple(self.round_times),
            max_per_round=self.max_per_round,
            max_per_day=self.max_per_day,
            max_concurrent_stocks=self.max_concurrent_stocks,
            max_concurrent_runs=self.max_concurrent_runs,
            signal_rules=tuple(self.signal_rules),
            rule_params=self.rule_params,
            ranking_kinds=tuple(self.ranking_kinds),
            ranking_limit=self.ranking_limit,
            condition_seqs=tuple(self.condition_seqs),
            intraday_entry_allowed=self.intraday_entry_allowed,
            slot_count=self.slot_count,
            min_score_by_regime=dict(self.min_score_by_regime),
            min_rr=self.min_rr,
            max_stop_pct=self.max_stop_pct,
            min_stop_pct=self.min_stop_pct,
            min_rr_by_regime=dict(self.min_rr_by_regime),
            max_stop_pct_by_regime=dict(self.max_stop_pct_by_regime),
            max_principles=self.max_principles,
            principle_auto_activate=self.principle_auto_activate,
            run_as_user_id=self.run_as_user_id or None,
            kis_server_id=self.kis_server_id or None,
            dart_server_id=self.dart_server_id or None,
            perplexity_server_id=self.perplexity_server_id or None,
            max_same_sector=self.max_same_sector,
            max_sector_ratio=self.max_sector_ratio,
            sector_ratio_min_positions=self.sector_ratio_min_positions,
            min_momentum_by_regime=dict(self.min_momentum_by_regime),
            judgement_params=self.judgement_params or None,
            trail_activation_pct=self.trail_activation_pct,
            trail_pct_bull=self.trail_pct_bull,
            trail_pct_other=self.trail_pct_other,
            trend_exit_down_days=self.trend_exit_down_days,
            late_exit_time=self.late_exit_time,
            macro_mode=self.macro_mode,
            macro_bars=self.macro_bars,
            macro_top_n=self.macro_top_n,
            macro_bottom_n=self.macro_bottom_n,
            macro_basis=self.macro_basis,
            industry_f2_mode=self.industry_f2_mode,
            reentry_mode=self.reentry_mode,
            fundamental_gate_mode=self.fundamental_gate_mode,
            journal_recall_mode=self.journal_recall_mode,
            correlation_mode=self.correlation_mode,
            distribution_mode=self.distribution_mode,
            fundamental_server_mode=self.fundamental_server_mode,
            position_sizing_mode=self.position_sizing_mode,
            reduced_slot_weight=self.reduced_slot_weight,
            sizing_score_margin=self.sizing_score_margin,
            extra_confirmation_mode=self.extra_confirmation_mode,
            extra_confirmation_by_regime=dict(self.extra_confirmation_by_regime),
            level_candidates_mode=self.level_candidates_mode,
            high_position_mode=self.high_position_mode,
            high_position_by_regime=dict(self.high_position_by_regime),
        )


def _settings_out(s: MarketAnalysisSetting) -> dict[str, Any]:
    return {
        "enabled": s.enabled,
        "round_times": list(s.round_times),
        "max_per_round": s.max_per_round,
        "max_per_day": s.max_per_day,
        "max_concurrent_stocks": s.max_concurrent_stocks,
        "max_concurrent_runs": s.max_concurrent_runs,
        "signal_rules": list(s.signal_rules),
        "rule_params": s.rule_params,
        "ranking_kinds": list(s.ranking_kinds),
        "ranking_limit": s.ranking_limit,
        "condition_seqs": list(s.condition_seqs),
        "intraday_entry_allowed": s.intraday_entry_allowed,
        "slot_count": s.slot_count,
        "min_score_by_regime": dict(s.min_score_by_regime),
        "min_rr": float(s.min_rr),
        "max_stop_pct": float(s.max_stop_pct),
        "min_stop_pct": float(s.min_stop_pct),
        "min_rr_by_regime": {k: float(v) for k, v in s.min_rr_by_regime.items()},
        "max_stop_pct_by_regime": {
            k: float(v) for k, v in s.max_stop_pct_by_regime.items()
        },
        "max_principles": s.max_principles,
        "principle_auto_activate": s.principle_auto_activate,
        "run_as_user_id": s.run_as_user_id,
        "kis_server_id": s.kis_server_id,
        "dart_server_id": s.dart_server_id,
        "perplexity_server_id": s.perplexity_server_id,
        "max_same_sector": s.max_same_sector,
        "max_sector_ratio": float(s.max_sector_ratio),
        "sector_ratio_min_positions": s.sector_ratio_min_positions,
        "min_momentum_by_regime": dict(s.min_momentum_by_regime),
        "judgement_params": s.judgement_params,
        "trail_activation_pct": float(s.trail_activation_pct),
        "trail_pct_bull": float(s.trail_pct_bull),
        "trail_pct_other": float(s.trail_pct_other),
        "trend_exit_down_days": s.trend_exit_down_days,
        "late_exit_time": s.late_exit_time,
        "macro_mode": s.macro_mode,
        "macro_bars": s.macro_bars,
        "macro_top_n": s.macro_top_n,
        "macro_bottom_n": s.macro_bottom_n,
        "macro_basis": s.macro_basis,
        "industry_f2_mode": s.industry_f2_mode,
        "reentry_mode": s.reentry_mode,
        "fundamental_gate_mode": s.fundamental_gate_mode,
        "journal_recall_mode": s.journal_recall_mode,
        "correlation_mode": s.correlation_mode,
        "distribution_mode": s.distribution_mode,
        "fundamental_server_mode": s.fundamental_server_mode,
        "position_sizing_mode": s.position_sizing_mode,
        "reduced_slot_weight": float(s.reduced_slot_weight),
        "sizing_score_margin": s.sizing_score_margin,
        "extra_confirmation_mode": s.extra_confirmation_mode,
        "extra_confirmation_by_regime": dict(s.extra_confirmation_by_regime),
        "level_candidates_mode": s.level_candidates_mode,
        "high_position_mode": s.high_position_mode,
        "high_position_by_regime": {
            k: float(v) for k, v in s.high_position_by_regime.items()
        },
    }


class EnabledBody(BaseModel):
    enabled: bool


class PrincipleBody(BaseModel):
    is_active: bool
    priority: str | None = None


class RoleAgentsBody(BaseModel):
    mapping: dict[str, str]


class RunNowBody(BaseModel):
    # 생략하면 서버가 서울 시각으로 정한다 (15:30 이후 장마감, 그 전 장중).
    # 예전 기본값 CLOSE 는 장중 수동 회차를 장마감으로 돌렸다 (2026-11-27).
    kind: RoundKind | None = None


def _invalid_setting(e: InvalidSettingError) -> HTTPException:
    return _error(422, "MA_INVALID_SETTING", "설정 값을 확인하세요.", errors=e.errors)


# ── 조회 (view) ────────────────────────────────────────────────────────────


@router.get("/dashboard")
async def get_dashboard(
    _user: User = Depends(require_view), api: Any = Depends(get_market_analysis_api)
) -> dict[str, Any]:
    return await _api(api).queries.dashboard(_rid())


@router.get("/index-chart")
async def get_index_chart(
    _user: User = Depends(require_view), api: Any = Depends(get_market_analysis_api)
) -> dict[str, Any]:
    """market-index-ytd-chart §4 — KOSPI·KOSDAQ YTD 등락률.

    KIS 실패도 200 + source_status.
    """
    return await _api(api).index_chart.chart(_rid())


@router.get("/positions")
async def list_positions(
    status_: Literal["open", "closed"] = Query("open", alias="status"),
    page: int = 1,
    size: int = 20,
    _user: User = Depends(require_view),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    return await _api(api).queries.positions(
        status=status_, page=page, size=size, request_id=_rid()
    )


@router.get("/positions/{position_id}")
async def get_position(
    position_id: int,
    _user: User = Depends(require_view),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    return _found(await _api(api).queries.position(position_id, _rid()), "포지션")


@router.get("/decisions")
async def list_decisions(
    kind: Literal["buy", "sell"] = "buy",
    decision: str | None = "skip",
    page: int = 1,
    size: int = 20,
    _user: User = Depends(require_view),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    return await _api(api).queries.decisions(
        kind=kind, decision=decision or None, page=page, size=size, request_id=_rid()
    )


@router.get("/decisions/gate-stats")
async def entry_gate_stats(
    period: Literal["today", "7d", "30d"] = "7d",
    regime: str | None = None,
    include_provisional: bool = True,
    min_rr: Decimal | None = Query(None, gt=0, le=100),
    max_stop_pct: Decimal | None = Query(None, gt=0, le=100),
    _user: User = Depends(require_view),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    """ma-entry-gate-diagnostics §4 — 매수 미진입 사유 집계·what-if (진입 판정 불변)."""
    return await _api(api).queries.entry_gate_stats(
        period=period,
        regime=regime or None,
        include_provisional=include_provisional,
        min_rr=min_rr,
        max_stop_pct=max_stop_pct,
        request_id=_rid(),
    )


@router.get("/decisions/outcome-stats")
async def outcome_stats(
    period: Literal["30d", "90d", "all"] = "90d",
    horizon: _Horizon = _Horizon.D5,
    regime: str | None = None,
    include_provisional: bool = True,
    _user: User = Depends(require_view),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    """ma-outcome-tracking §4.2 — 매수 판단 뒤 5·10·20거래일 결과 집계."""
    return await _api(api).outcome_queries.stats(
        period=period,
        horizon=int(horizon),
        regime=regime or None,
        include_provisional=include_provisional,
        request_id=_rid(),
    )


@router.post("/outcomes/run-now", status_code=status.HTTP_202_ACCEPTED)
async def post_outcome_run_now(
    _user: User = Depends(require_manage),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    """ma-outcome-tracking §4.3 — 사후 성과 갱신을 지금 시작한다 (스위치·시각 무관)."""
    try:
        run_id = await _api(api).outcomes.run_now(_rid())
    except RoundBusyError:
        raise _error(
            409,
            "MA_ROUND_RUNNING",
            "실행 중인 회차가 있습니다. 끝난 뒤 다시 시도하세요.",
        ) from None
    except OutcomeBusyError:
        raise _error(
            409, "MA_OUTCOME_RUNNING", "성과 갱신이 이미 실행 중입니다."
        ) from None
    return {"run_id": run_id}


@router.get("/reports")
async def list_reports(
    symbol: str | None = None,
    trade_date: date | None = Query(None, alias="date"),
    page: int = 1,
    size: int = 20,
    _user: User = Depends(require_view),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    return await _api(api).queries.reports(
        symbol=symbol, trade_date=trade_date, page=page, size=size, request_id=_rid()
    )


@router.get("/reports/{report_id}")
async def get_report(
    report_id: int,
    _user: User = Depends(require_view),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    return _found(await _api(api).queries.report(report_id, _rid()), "리포트")


@router.get("/insights")
async def get_insights(
    _user: User = Depends(require_view), api: Any = Depends(get_market_analysis_api)
) -> dict[str, Any]:
    return await _api(api).queries.insights(_rid())


@router.get("/rounds")
async def list_rounds(
    page: int = 1,
    size: int = 20,
    _user: User = Depends(require_view),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    return await _api(api).queries.rounds(page=page, size=size, request_id=_rid())


@router.get("/rounds/{round_id}")
async def get_round(
    round_id: int,
    _user: User = Depends(require_view),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    return _found(await _api(api).queries.round(round_id, _rid()), "회차")


@router.get("/settings")
async def get_settings(
    _user: User = Depends(require_view), api: Any = Depends(get_market_analysis_api)
) -> dict[str, Any]:
    return _settings_out(await _api(api).settings.get(_rid()))


@router.get("/role-agents")
async def get_role_agents(
    _user: User = Depends(require_view), api: Any = Depends(get_market_analysis_api)
) -> dict[str, Any]:
    mapping = await _api(api).roles.get_all(_rid())
    return {
        "roles": [
            {
                "role": role.value,
                "name": ROLE_NAMES[role],
                "agent_id": mapping.get(role),
            }
            for role in AgentRole
        ]
    }


# ── 변경 (manage) ──────────────────────────────────────────────────────────


@router.put("/settings")
async def put_settings(
    body: SettingsBody,
    user: User = Depends(require_manage),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    try:
        saved = await _api(api).update_settings.execute(
            body.to_setting(), updated_by=str(user.id), request_id=_rid()
        )
    except InvalidSettingError as e:
        raise _invalid_setting(e) from None
    return _settings_out(saved)


@router.put("/settings/enabled")
async def put_enabled(
    body: EnabledBody,
    user: User = Depends(require_manage),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    try:
        saved = await _api(api).set_enabled.execute(
            body.enabled, updated_by=str(user.id), request_id=_rid()
        )
    except InvalidSettingError as e:
        raise _invalid_setting(e) from None
    return {"enabled": saved.enabled}


@router.patch("/principles/{principle_id}")
async def patch_principle(
    principle_id: int,
    body: PrincipleBody,
    user: User = Depends(require_manage),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    try:
        await _api(api).set_principle_active.execute(
            principle_id=principle_id,
            is_active=body.is_active,
            priority=body.priority,
            updated_by=str(user.id),
            request_id=_rid(),
        )
    except PrincipleNotFoundError:
        raise _not_found("원칙") from None
    except InvalidPriorityError:
        raise _error(
            422,
            "MA_INVALID_SETTING",
            "우선순위는 high·medium·low 중 하나입니다.",
            errors={"priority": "high·medium·low 중 하나"},
        ) from None
    return {"id": principle_id, "is_active": body.is_active, "priority": body.priority}


@router.put("/role-agents")
async def put_role_agents(
    body: RoleAgentsBody,
    user: User = Depends(require_manage),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    known = {role.value: role for role in AgentRole}
    unknown = sorted(k for k in body.mapping if k not in known)
    if unknown:
        raise _error(422, "MA_ROLE_AGENT_INVALID", "모르는 역할입니다.", roles=unknown)
    try:
        mapping = await _api(api).set_role_agents.execute(
            {known[k]: v for k, v in body.mapping.items()},
            updated_by=str(user.id),
            request_id=_rid(),
        )
    except RoleAgentInvalidError as e:
        raise _error(
            422,
            "MA_ROLE_AGENT_INVALID",
            "에이전트가 없거나 삭제되었습니다.",
            roles=e.roles,
        ) from None
    return {"mapping": {role.value: agent for role, agent in mapping.items()}}


@router.post("/role-agents/{role}/reset-prompt")
async def post_reset_prompt(
    role: str,
    user: User = Depends(require_manage),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    """역할 에이전트 지침을 기본값으로 바꾼다 (ma-judgement-criteria §4.2)."""
    known = {r.value: r for r in AgentRole}
    if role not in known:
        raise _error(422, "MA_ROLE_AGENT_INVALID", "모르는 역할입니다.", roles=[role])
    service = _api(api).reset_role_prompt
    if service is None:
        raise _error(503, "MA_UNAVAILABLE", "지침 되돌리기를 쓸 수 없습니다.")
    try:
        agent_id, chars = await service.execute(
            role=known[role], updated_by=str(user.id), request_id=_rid()
        )
    except RoleAgentNotFoundError:
        raise _error(
            404,
            "MA_ROLE_AGENT_NOT_FOUND",
            "이 역할에 연결된 에이전트가 없습니다. "
            "기본 에이전트 만들기를 먼저 실행하세요.",
            roles=[role],
        ) from None
    except RoleAgentInvalidError as e:
        raise _error(
            422,
            "MA_ROLE_AGENT_INVALID",
            "에이전트가 없거나 삭제되었습니다.",
            roles=e.roles,
        ) from None
    return {"role": role, "agent_id": agent_id, "prompt_chars": chars}


@router.post("/bootstrap-agents")
async def post_bootstrap(
    user: User = Depends(require_manage), api: Any = Depends(get_market_analysis_api)
) -> dict[str, Any]:
    items = await _api(api).bootstrap.execute(
        owner_user_id=str(user.id), request_id=_rid()
    )
    return {
        "items": [
            {
                "role": i.role.value,
                "status": i.status.value,
                "agent_id": i.agent_id,
                "error": i.error,
            }
            for i in items
        ]
    }


@router.post("/rounds/run-now", status_code=status.HTTP_202_ACCEPTED)
async def post_run_now(
    body: RunNowBody,
    user: User = Depends(require_manage),
    api: Any = Depends(get_market_analysis_api),
) -> dict[str, Any]:
    try:
        round_id = await _api(api).run_now.execute(
            body.kind, requested_by=str(user.id), request_id=_rid()
        )
    except RoundBusyError:
        raise _error(
            409,
            "MA_ROUND_RUNNING",
            "실행 중인 회차가 있습니다. 끝난 뒤 다시 시도하세요.",
        ) from None
    return {"round_id": round_id}
