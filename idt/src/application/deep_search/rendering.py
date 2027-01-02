"""Evidence → 본문/요약 렌더 (Design §10.4, FR-15/FR-16).

LLM을 호출하지 않는다. finalize 노드의 순수 변환부.
"""
from __future__ import annotations

import re
from html import unescape

from src.domain.deep_search.freshness import FreshnessResult
from src.domain.deep_search.policies import CoveragePolicy
from src.domain.deep_search.schemas import Evidence, Requirement, SearchResultText

# FR-16: 미충족 요구를 본문에 명시해 final_answer의 환각을 막는다.
MISSING_MARK = "[미확보]"

SUMMARY_MAX_CHARS = 512
_RAW_HEAD = 4000

_RESULT_BLOCK = re.compile(r"<result>(.*?)(?=<result>|\Z)", re.DOTALL)
_RESULT_URL = re.compile(r"<url>(.*?)</url>", re.DOTALL)


def number_results(text: str) -> tuple[str, list[str]]:
    """검색 결과에 번호를 붙이고 번호순 주소를 돌려준다 (web-search-freshness §5.3).

    LLM이 긴 주소를 옮겨 적다 틀리지 않게 번호만 고르게 한다. 블록 형식이 아닌
    도구 출력은 그대로 두고 빈 목록을 돌려준다.
    """
    urls: list[str] = []

    def mark(block: re.Match[str]) -> str:
        url = _RESULT_URL.search(block[1])
        urls.append(unescape(url[1]).strip() if url else "")
        return f'<result no="{len(urls)}">{block[1]}'

    return _RESULT_BLOCK.sub(mark, text), urls


def _basis_line(result: FreshnessResult) -> str:
    if not result.as_of:
        return "기준일: 확인되지 않음 (이후 변경 여부 미확인)"
    mark = "최근 1개월 자료로 확인" if result.confirmed else "이후 변경 여부 미확인"
    return f"기준일: {result.as_of} ({mark})"


def _render_group(
    requirement: Requirement,
    items: list[Evidence],
    basis: FreshnessResult | None = None,
) -> list[str]:
    if not items:
        return [f"{MISSING_MARK} {requirement.description} — 검색으로 확인되지 않음"]

    lines = [f"■ {requirement.description}"]
    if basis is not None:
        lines.append(_basis_line(basis))
    lines.extend(f"- {ev.content} (출처: {ev.source})" for ev in items)
    if basis is not None and basis.omitted:
        # 답변이 수집한 이력을 "자료에 없다"고 쓰지 않게 한다 (§5.3).
        lines.append(f"(검색 결과에 있으나 다른 값 {basis.omitted}건은 싣지 않음)")
    return lines


def render_evidence_body(
    requirements: list[Requirement],
    evidence: list[Evidence],
    freshness: dict[str, FreshnessResult] | None = None,
) -> str:
    """requirement별로 근거를 묶어 본문을 만든다 (FR-15).

    web-search-freshness D-04: 현재 값 요구는 채택한 근거만 싣는다.
    """
    freshness = freshness or {}
    by_requirement: dict[str, list[Evidence]] = {r.id: [] for r in requirements}
    for ev in evidence:
        by_requirement.setdefault(ev.requirement_id, []).append(ev)

    lines: list[str] = []
    for requirement in requirements:
        basis = freshness.get(requirement.id)
        items = by_requirement[requirement.id] if basis is None else list(basis.adopted)
        lines.extend(_render_group(requirement, items, basis))
        lines.append("")
    return "\n".join(lines).strip()


def render_raw_body(raw_results: list[SearchResultText]) -> str:
    """추출이 무너졌거나 검색이 실패했을 때의 본문 (E4/E6)."""
    blocks: list[str] = []
    for query, ok, text, _ in raw_results:
        header = f"■ 검색: {query}" if ok else f"■ 검색: {query} — 실패"
        blocks.append(f"{header}\n{text[:_RAW_HEAD]}")
    return "\n\n".join(blocks) if blocks else "검색 결과가 없습니다."


def _freshness_summary(freshness: dict[str, FreshnessResult]) -> list[str]:
    results = list(freshness.values())
    return [
        f"current={len(results)}",
        f"as_of={','.join(r.as_of or '-' for r in results)}",
        f"confirmed={sum(r.confirmed for r in results)}/{len(results)}",
    ]


def render_summary(
    state: dict, freshness: dict[str, FreshnessResult] | None = None,
) -> str:
    """step output 요약 (FR-14) — 512자 상한."""
    requirements = state.get("requirements") or []
    parts = [
        f"strategy={state.get('strategy') or 'unknown'}",
        f"iteration={state.get('iteration', 0)}",
        f"coverage={CoveragePolicy.satisfied_count(requirements)}/{len(requirements)}",
        f"stop={state.get('stop_reason') or 'unknown'}",
        f"queries={len(state.get('query_history') or [])}",
        f"evidence={len(state.get('evidence') or [])}",
    ]
    if freshness:
        parts.extend(_freshness_summary(freshness))
    if state.get("plan_fallback"):
        parts.append("fallback=True")
    if state.get("extract_degraded"):
        parts.append("degraded=True")
    return " ".join(parts)[:SUMMARY_MAX_CHARS]
