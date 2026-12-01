"""판단 에이전트 답변 → BuyVerdict / SellVerdict (DD8).

Design Ref: stock-analysis-agents §7 JSON 파싱 — 마지막 ```json 블록 → pydantic 검증
→ 실패 시 보조 LLM 재구조화 1회 → 그래도 실패하면 None (호출자가 매수 skip ·
매도 hold 로 내린다, U9). 숫자는 검증만
하고 고치지 않는다 — 진입 여부는 게이트가 정한다.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from src.application.market_analysis.ports import StructuredExtractor
from src.domain.market_analysis.account import BuyVerdict, SellVerdict
from src.domain.market_analysis.judgement_facts import RejectionCode
from src.domain.market_analysis.macro_risk import HighRiskPolicy

_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
_PERIODS = ("단기", "중기", "장기")
_CODES = frozenset(c.value for c in RejectionCode)
_FUNDAMENTAL_KEYS = ("F1", "F2", "F3", "F4")
_FUNDAMENTAL_RESULTS = frozenset({"pass", "fail", "no_data"})


def _fundamentals(value: Any) -> dict[str, dict[str, str]] | None:
    """F1~F4 만, 결과는 pass|fail|no_data(대소문자 무시). 형식이 틀린 항목은 버린다."""
    if not isinstance(value, dict):
        return None
    checks: dict[str, dict[str, str]] = {}
    for key in _FUNDAMENTAL_KEYS:
        item = value.get(key)
        result = (
            str(item.get("result", "")).strip().lower()
            if isinstance(item, dict)
            else ""
        )
        if result in _FUNDAMENTAL_RESULTS:
            checks[key] = {"result": result, "note": str(item.get("note") or "")[:300]}
    return checks or None


def _price(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        price = Decimal(str(value).replace(",", "").replace("원", "").strip())
    except InvalidOperation:
        raise ValueError("price must be a number") from None
    # NaN 은 비교에서 InvalidOperation(ValueError 아님)을 내 pydantic 밖으로
    # 새고, Infinity 는 양수라 통과한다 — 비교 전에 유한수만 받는다
    if not price.is_finite():
        raise ValueError("price must be finite")
    if price <= 0:
        raise ValueError("price must be positive")
    return price


class BuyVerdictModel(BaseModel):
    """매수 판단 JSON v2 (ma-judgement-criteria §5.2). 모르는 키(sector 등)는 버린다."""

    score: int = Field(ge=1, le=10)
    decision: Literal["enter", "skip"]
    target_price: Decimal | None = None
    stop_loss: Decimal | None = None
    investment_period: str | None = None
    rationale: str = Field(default="", max_length=4000)
    skip_reason: str | None = Field(default=None, max_length=1000)
    fundamental_check: dict[str, dict[str, str]] | None = None
    momentum_signal_count: int | None = None
    rejection_codes: list[str] = Field(default_factory=list)

    @field_validator("fundamental_check", mode="before")
    @classmethod
    def _fundamentals(cls, v: Any) -> dict[str, dict[str, str]] | None:
        return _fundamentals(v)

    @field_validator("momentum_signal_count", mode="before")
    @classmethod
    def _count(cls, v: Any) -> int | None:
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None

    @field_validator("rejection_codes", mode="before")
    @classmethod
    def _codes(cls, v: Any) -> list[str]:
        return (
            [str(c).strip() for c in v if str(c).strip()] if isinstance(v, list) else []
        )

    @field_validator("decision", mode="before")
    @classmethod
    def _lower(cls, v: Any) -> Any:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("target_price", "stop_loss", mode="before")
    @classmethod
    def _prices(cls, v: Any) -> Decimal | None:
        return _price(v)

    @field_validator("investment_period", mode="before")
    @classmethod
    def _period(cls, v: Any) -> str | None:
        return v if v in _PERIODS else None

    def to_verdict(self) -> BuyVerdict:
        return BuyVerdict(
            score=self.score,
            decision=self.decision,
            target_price=self.target_price,
            stop_loss=self.stop_loss,
            investment_period=self.investment_period,
            rationale=self.rationale,
            skip_reason=self.skip_reason or None,
            fundamental_check=self.fundamental_check,
            momentum_signal_count=self.momentum_signal_count,
            rejection_codes=tuple(c for c in self._normalized() if c in _CODES),
            unknown_codes=tuple(
                raw
                for raw, c in zip(self.rejection_codes, self._normalized(), strict=True)
                if c not in _CODES
            ),
        )

    def _normalized(self) -> list[str]:
        return [c.upper() for c in self.rejection_codes]


class SellVerdictModel(BaseModel):
    action: Literal["hold", "sell", "adjust"]
    new_target_price: Decimal | None = None
    new_stop_loss: Decimal | None = None
    confidence: int = Field(ge=1, le=10)
    reason: str = Field(default="", max_length=4000)

    @field_validator("action", mode="before")
    @classmethod
    def _lower(cls, v: Any) -> Any:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("new_target_price", "new_stop_loss", mode="before")
    @classmethod
    def _prices(cls, v: Any) -> Decimal | None:
        return _price(v)

    def to_verdict(self) -> SellVerdict:
        return SellVerdict(
            action=self.action,
            new_target_price=self.new_target_price,
            new_stop_loss=self.new_stop_loss,
            confidence=self.confidence,
            reason=self.reason,
        )


def last_json_object(text: str) -> dict[str, Any] | None:
    """마지막 코드블록의 JSON 객체. 코드블록이
    없으면 답변 전체를 JSON 으로 읽어 본다."""
    blocks = _FENCE.findall(text or "")
    candidates = [blocks[-1]] if blocks else [(text or "").strip()]
    for raw in candidates:
        try:
            # strict=False — 문자열 안의 실제 줄바꿈(항목별 줄 rationale)을 허용한다.
            # 엄격 모드면 보조 LLM 추출을 한 번 더 부르게 된다.
            value = json.loads(raw, strict=False)
        except (json.JSONDecodeError, ValueError):
            return None
        return value if isinstance(value, dict) else None
    return None


async def parse_model(
    answer: str,
    model: type[BaseModel],
    extractor: StructuredExtractor | None,
    request_id: str,
) -> tuple[Any, str]:
    raw = last_json_object(answer)
    if raw is not None:
        try:
            return model.model_validate(raw), "json"
        except ValidationError:
            pass
    if extractor is not None and answer.strip():
        extracted = await extractor.extract(
            text=answer, schema=model, request_id=request_id
        )
        if extracted is not None:
            return extracted, "extracted"
    return None, "failed"


async def parse_buy(
    answer: str, extractor: StructuredExtractor | None, *, request_id: str
) -> tuple[BuyVerdict | None, str]:
    """(판단, 파싱 경로 json|extracted|failed)."""
    model, mode = await parse_model(answer, BuyVerdictModel, extractor, request_id)
    return (model.to_verdict() if model is not None else None), mode


async def parse_sell(
    answer: str, extractor: StructuredExtractor | None, *, request_id: str
) -> tuple[SellVerdict | None, str]:
    model, mode = await parse_model(answer, SellVerdictModel, extractor, request_id)
    return (model.to_verdict() if model is not None else None), mode


# ── 시장 브리프 (macro-sector-brief §11.1) ─────────────────────────────────


class BriefEventModel(BaseModel):
    """모양만 본다. 값(허용 업종·심각도·날짜)은 도메인 BriefFilterPolicy 가 거른다."""

    title: str = ""
    severity: str = ""
    affected_sectors: list[str] = Field(default_factory=list)
    source_date: str | None = None
    source: str | None = None
    evidence: str | None = None
    """검색 원문 인용 (macro-brief-high-scope §3.1). 원문 대조는 도메인 필터가 한다."""

    @field_validator("evidence", mode="before")
    @classmethod
    def _clip_evidence(cls, v: Any) -> str | None:
        """길거나 문자열이 아니어도 거부하지 않는다.

        거부하면 브리프 전체가 버려진다(Check M-6 과 같은 이유).
        """
        return None if v is None else str(v)[: HighRiskPolicy.EVIDENCE_MAX]


class BriefThemeModel(BaseModel):
    name: str = ""
    sectors: list[str] = Field(default_factory=list)
    source_date: str | None = None


BRIEF_SUMMARY_MAX = 2000


class BriefModel(BaseModel):
    summary: str | None = None
    risk_events: list[BriefEventModel] = Field(default_factory=list)
    themes: list[BriefThemeModel] = Field(default_factory=list)

    @field_validator("summary", mode="before")
    @classmethod
    def _clip_summary(cls, v: Any) -> str | None:
        """Check M-6: 길면 자른다 — 거부하면 이벤트·테마까지 버려진다."""
        return None if v is None else str(v)[:BRIEF_SUMMARY_MAX]


async def parse_brief(
    answer: str, extractor: StructuredExtractor | None, *, request_id: str
) -> BriefModel | None:
    model, _mode = await parse_model(answer, BriefModel, extractor, request_id)
    return model
