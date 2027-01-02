"""deep-search-pipeline 도메인 스키마 (Design §3).

Requirement / Evidence / SearchQuery 는 검색 파이프라인의 상태 단위이며,
`merge_evidence`는 LangGraph state reducer로 쓰이지만 **순수 함수**다 (D5).
이 모듈은 외부 라이브러리를 import하지 않는다 (§9.2).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Annotated, NamedTuple, TypedDict

# ── 상수 ─────────────────────────────────────────────────────────

# requirement 하나가 보유할 수 있는 최대 근거 수. 초과분은 confidence 낮은 순 절삭.
MAX_EVIDENCE_PER_REQUIREMENT = 8

# 중복 판정에 사용할 content 접두 길이 — 렌더 길이 편차를 흡수한다.
DEDUP_CONTENT_PREFIX = 120

RECENT_QUERY_SUFFIX = " (최근 1개월)"


class StopReason(str, Enum):
    """루프 종료 사유 (Design §3.1) — 로그·요약 문자열의 단일 출처."""

    COMPLETE = "complete"            # 모든 requirement 충족
    MAX_ITERATION = "max_iteration"  # 반복 상한 도달
    NO_GAIN = "no_gain"              # 새 근거 0건
    EXHAUSTED = "exhausted"          # 재검색 전략 소진 (검색 전량 실패 포함)
    EVAL_FAILED = "eval_failed"      # 충족 판정 불가 → fail-open 종료 (D7)
    FALLBACK = "fallback"            # 서브그래프 예외 → legacy 단일 쿼리 경로 (E10)


# ── 엔티티 ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class Requirement:
    """질문이 요구하는 정보 단위 하나 (fact slot).

    AD-5: entity/metric/period 같은 도메인 어휘는 고정 필드가 아니라
    `constraints`의 선택 키다. 코어는 이 키를 이름으로 분기하지 않는다.
    """

    id: str
    description: str
    constraints: dict[str, str] = field(default_factory=dict)
    status: str = "missing"  # missing | satisfied
    current: bool = False  # 지금 시점의 값을 요구하는가 (web-search-freshness D-01)


@dataclass(frozen=True)
class SearchQuery:
    """requirement 하나를 겨냥한 검색 쿼리."""

    requirement_id: str
    query: str
    recent: bool = False  # 최근 기간으로 제한한 검색인가

    @property
    def history_label(self) -> str:
        """검색 이력 표기 — 같은 검색어라도 기간 제한 여부로 구분한다."""
        return f"{self.query}{RECENT_QUERY_SUFFIX}" if self.recent else self.query


class SearchResultText(NamedTuple):
    """검색 1회의 결과."""

    query: str
    ok: bool
    text: str
    recent: bool = False


@dataclass(frozen=True)
class Evidence:
    """검색 결과에서 추출한 구조화 근거.

    `source`는 필수다 — 비어 있으면 CoveragePolicy.is_admissible이 폐기한다 (E7).
    """

    requirement_id: str
    content: str
    source: str
    confidence: float = 0.0
    attrs: dict[str, str] = field(default_factory=dict)
    value: str = ""       # 요구에 답하는 핵심 값
    as_of: str = ""       # 그 값이 유효하다고 원문이 밝힌 날짜
    recent: bool = False  # 최근 기간 검색에서 나왔는가
    url: str = ""         # 이 내용이 실린 검색 결과의 주소 (source는 매체명일 수 있다)


# ── EvidenceStore (reducer) ──────────────────────────────────────


def _dedup_key(evidence: Evidence) -> tuple[str, ...]:
    """web-search-freshness §3.1: 본문이 같아도 값·기준일이 다르면 다른 근거다."""
    return (
        evidence.requirement_id,
        evidence.url or evidence.source,
        evidence.content[:DEDUP_CONTENT_PREFIX],
        evidence.value.strip(),
        evidence.as_of.strip(),
    )


def _apply_cap(items: list[Evidence], cap: int) -> list[Evidence]:
    """requirement별 상한 초과분을 최근 검색 근거를 남기며 confidence 낮은 순으로 절삭.

    값이 있는 근거(현재 값 요구)는 여기서 버리지 않는다. 최신 값을 고르기 전에 자르면
    최신 근거가 빠질 수 있으므로 FreshnessPolicy가 고른 뒤에 제한한다.
    """
    by_requirement: dict[str, list[int]] = defaultdict(list)
    for index, evidence in enumerate(items):
        if not evidence.value.strip():
            by_requirement[evidence.requirement_id].append(index)

    dropped: set[int] = set()
    for indices in by_requirement.values():
        if len(indices) <= cap:
            continue
        ranked = sorted(
            indices, key=lambda i: (items[i].recent, items[i].confidence), reverse=True,
        )
        dropped.update(ranked[cap:])

    if not dropped:
        return items
    return [ev for index, ev in enumerate(items) if index not in dropped]


def merge_evidence(
    existing: list[Evidence], new: list[Evidence],
) -> list[Evidence]:
    """LangGraph state reducer — EvidenceStore 역할 (D5).

    - 중복(requirement_id, url 또는 source, content 접두, 값, 기준일)은 1건으로 병합하며
      confidence가 높은 쪽을 남긴다.
    - 기존 항목의 순서를 보존하고 신규 항목을 뒤에 잇는다.
    - requirement별 MAX_EVIDENCE_PER_REQUIREMENT를 초과하면 confidence 낮은 순 절삭.

    LangGraph 리듀서 계약상 시그니처는 반드시 (a, b) -> c 두 개여야 한다.
    """
    if not new:
        return list(existing)

    merged: dict[tuple[str, ...], Evidence] = {}
    for evidence in [*existing, *new]:
        key = _dedup_key(evidence)
        previous = merged.get(key)
        if previous is None:
            merged[key] = evidence
            continue
        winner = evidence if evidence.confidence > previous.confidence else previous
        # web-search-freshness §3.1: 어느 쪽이 남아도 최근 확인 사실은 유지한다.
        merged[key] = replace(winner, recent=evidence.recent or previous.recent)

    return _apply_cap(list(merged.values()), MAX_EVIDENCE_PER_REQUIREMENT)


def count_new_evidence(existing: list[Evidence], incoming: list[Evidence]) -> int:
    """실제로 새로 확보된 근거 수 — NO_GAIN 판정 입력 (Design §3.2)."""
    known = {_dedup_key(ev) for ev in existing}
    return len({_dedup_key(ev) for ev in incoming} - known)


# ── 워크플로우 State ─────────────────────────────────────────────


class DeepSearchState(TypedDict):
    """서브그래프 State (Design §3.2).

    `evidence`의 Annotated 리듀서는 stdlib typing만 사용하므로 이 모듈에
    langgraph 의존이 생기지 않는다.
    """

    question: str
    context: str
    user_context: str
    strategy: str  # single | parallel | iterative
    requirements: list[Requirement]
    pending_queries: list[SearchQuery]
    query_history: list[str]
    raw_results: list[SearchResultText]
    seen_urls: list[str]
    evidence: Annotated[list[Evidence], merge_evidence]
    iteration: int
    new_evidence_count: int
    can_retry: bool
    stop_reason: str
    search_ok: bool
    extract_degraded: bool
    plan_fallback: bool
    llm_chars: int
    body: str      # finalize 산출 — 워커 메시지 본문
    summary: str   # finalize 산출 — step output 요약
    freshness_notes: list[dict]  # finalize 산출 — 현재 값의 기준일 정보
