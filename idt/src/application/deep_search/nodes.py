"""deep-search-pipeline 노드 (Design §2.1).

plan → execute → extract → evaluate → (execute | finalize)

Design Ref §6.1: 모든 LLM 단계는 graceful fallback한다 — 어떤 실패도 그래프를
중단시키지 않는다.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any

from src.application.deep_search.llm_schemas import (
    CoverageVerdictOut,
    EvidenceExtractOut,
    EvidenceOut,
    SearchPlanOut,
    to_mapping,
)
from src.application.deep_search.prompts import (
    EVALUATE_CURRENT_RULES,
    EVALUATE_SYSTEM_PROMPT,
    EXTRACT_CURRENT_RULES,
    EXTRACT_SYSTEM_PROMPT,
    PLAN_SYSTEM_PROMPT,
)
from src.application.deep_search.rendering import (
    number_results,
    render_evidence_body,
    render_raw_body,
    render_summary,
)
from src.domain.hallucination.grounding import INTERNAL_LLM_TAG
from src.domain.deep_search.freshness import FreshnessPolicy, FreshnessResult
from src.domain.deep_search.policies import CoveragePolicy, DeepSearchBudgetPolicy
from src.domain.deep_search.schemas import (
    Evidence,
    Requirement,
    SearchQuery,
    SearchResultText,
    StopReason,
    count_new_evidence,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface


@dataclass
class NodeDeps:
    """노드가 필요로 하는 주입 의존 (Design §9.2 — 내부 생성 금지)."""

    tool: Any
    llm: Any
    budget: DeepSearchBudgetPolicy
    logger: LoggerInterface
    user_context: str = ""
    today: date | None = None  # 에이전트 시간대의 오늘. None이면 UTC 기준


def _system(deps: NodeDeps, prompt: str) -> dict:
    """사용자 컨텍스트 블록을 system prompt 앞에 prepend (§7)."""
    return {"role": "system", "content": deps.user_context + prompt}


def _describe(requirements: list[Requirement]) -> str:
    return "\n".join(
        f"- {r.id}: {r.description} / 조건: {r.constraints or '없음'} / 상태: {r.status}"
        + (" / 현재 값 요구" if r.current else "")
        for r in requirements
    )


def _today(deps: NodeDeps) -> date:
    return deps.today or datetime.now(UTC).date()


def _with_current_rules(
    requirements: list[Requirement], prompt: str, rules: str
) -> str:
    return prompt + rules if any(r.current for r in requirements) else prompt


def _resolve_current(deps: NodeDeps, state: dict) -> dict[str, FreshnessResult]:
    """현재 값 요구별 최신 판정 (web-search-freshness §3.2)."""
    return {
        r.id: FreshnessPolicy.resolve(r, state["evidence"], _today(deps))
        for r in state["requirements"] if r.current
    }


def _within_total(
    deps: NodeDeps, queries: list[SearchQuery], used: int
) -> list[SearchQuery]:
    kept, dropped = deps.budget.fit_total(queries, used)
    if dropped:
        deps.logger.warning(
            "deep_search queries dropped by search budget",
            dropped=dropped, limit=deps.budget.max_search_total,
        )
    return kept


def _expand_recent(
    queries: list[SearchQuery], current: set[str], recent_only: set[str] = frozenset(),
) -> list[SearchQuery]:
    """현재 값 요구의 쿼리에 최근 검색을 더한다. 예산에서 먼저 빠지도록 뒤에 둔다."""
    general = [q for q in queries if q.requirement_id not in recent_only]
    recent = [replace(q, recent=True) for q in queries if q.requirement_id in current]
    return general + recent


# ── plan (D1: 이해 + 분해 + 쿼리를 1콜로) ───────────────────────


async def _invoke_plan(deps: NodeDeps, state: dict) -> tuple[SearchPlanOut | None, int]:
    user_content = f"[대화 맥락]\n{state['context']}\n\n[질문]\n{state['question']}"
    try:
        out = await deps.llm.with_structured_output(SearchPlanOut).ainvoke([
            _system(deps, PLAN_SYSTEM_PROMPT),
            {"role": "user", "content": user_content},
        ], config={"tags": [INTERNAL_LLM_TAG]})
    except Exception as e:
        deps.logger.warning("deep_search plan failed, using original question", error=str(e))
        return None, 0
    return out, len(out.reasoning or "")


def _cap_single_strategy(
    deps: NodeDeps,
    strategy: str,
    requirements: list[Requirement],
    queries: list[SearchQuery],
) -> tuple[list[Requirement], list[SearchQuery]]:
    """G-01/FR-02: `single`이면 요구를 1개로 강제한다.

    프롬프트 준수에만 맡기면 "single인데 N쿼리 팬아웃"이 가능해 R1(비용 폭증)의
    유일한 조기 탈출 장치가 무력해진다. 규칙은 코드가 보증한다.
    """
    if strategy != "single" or len(requirements) <= 1:
        return requirements, queries

    deps.logger.warning(
        "deep_search single strategy produced multiple requirements, capping to one",
        requirements=len(requirements), queries=len(queries),
    )
    head = requirements[0]
    kept = [q for q in queries if q.requirement_id == head.id][:1]
    return [head], kept or [SearchQuery(requirement_id=head.id, query=head.description)]


def _build_plan(
    deps: NodeDeps, out: SearchPlanOut,
) -> tuple[list[Requirement], list[SearchQuery]]:
    requirements = [
        Requirement(
            id=r.id,
            description=r.description,
            constraints=to_mapping(r.constraints),  # D19: key/value 목록 → dict
            current=r.current,
        )
        for r in out.requirements
        if r.id and r.description.strip()
    ]
    known = {r.id for r in requirements}
    queries = [
        SearchQuery(requirement_id=q.requirement_id, query=q.query.strip())
        for q in out.queries
        if q.requirement_id in known and q.query.strip()
    ]
    if requirements and not queries:
        queries = [SearchQuery(r.id, r.description) for r in requirements]

    requirements, queries = _cap_single_strategy(
        deps, out.strategy, requirements, queries,
    )
    kept, dropped = deps.budget.truncate_queries(queries)
    if dropped:
        deps.logger.warning(
            "deep_search plan queries truncated",
            dropped=dropped, limit=deps.budget.max_query_per_iteration,
        )
    expanded = _expand_recent(kept, {r.id for r in requirements if r.current})
    return requirements, _within_total(deps, expanded, used=0)


def _fallback_plan(state: dict, chars: int) -> dict:
    """E1: 원 질문 하나를 단일 요구로 삼는다 — legacy 동등 경로."""
    question = state["question"]
    return {
        "strategy": "single",
        "requirements": [Requirement(id="r1", description=question)],
        "pending_queries": [SearchQuery(requirement_id="r1", query=question)],
        "plan_fallback": True,
        "llm_chars": state["llm_chars"] + chars,
    }


def make_plan_node(deps: NodeDeps):
    async def plan_node(state: dict) -> dict:
        deps.logger.info("deep_search plan_node", question_length=len(state["question"]))
        out, chars = await _invoke_plan(deps, state)
        if out is None:
            return _fallback_plan(state, chars)

        requirements, queries = _build_plan(deps, out)
        if not requirements or not queries:
            deps.logger.warning("deep_search plan produced empty plan, using fallback")
            return _fallback_plan(state, chars)

        return {
            "strategy": out.strategy,
            "requirements": requirements,
            "pending_queries": queries,
            "plan_fallback": False,
            "llm_chars": state["llm_chars"] + chars,
        }

    return plan_node


# ── execute (도구 병렬) ─────────────────────────────────────────


def _as_text(result: Any) -> str:
    return result if isinstance(result, str) else str(result)


def _search_failed(
    deps: NodeDeps, query: str, error: Exception, recent: bool = False,
) -> SearchResultText:
    deps.logger.error("deep_search search failed", exception=error, recent=recent)
    return SearchResultText(query, False, f"검색 실패: {error}", recent)


async def _search_recent(deps: NodeDeps, query: str) -> SearchResultText:
    """최근 기간 검색 1회.

    Design Ref: web-search-freshness D-09 — 기간 조건 없이 다시 부르지 않는다.
    일반 결과가 최근 결과로 표시되면 옛 값이 최신으로 확인된다.
    """
    accepted = getattr(deps.tool, "args", None)
    if isinstance(accepted, dict) and "time_range" not in accepted:
        # LangChain 도구는 스키마에 없는 인자를 조용히 버린다.
        return _search_failed(
            deps, query, ValueError("time_range 미지원 도구"), recent=True
        )
    payload = {
        "query": query,
        "max_results": deps.budget.max_result_per_query,
        "time_range": deps.budget.recent_time_range,
    }
    try:
        text = _as_text(await deps.tool.ainvoke(payload))
    except Exception as e:
        return _search_failed(deps, query, e, recent=True)
    return SearchResultText(query, True, text, recent=True)


async def safe_search(
    deps: NodeDeps, query: str, recent: bool = False,
) -> SearchResultText:
    """검색 1회. 예외는 실패 결과로 흡수한다 (E3).

    D8: 도구가 max_results를 받지 않으면 query만으로 한 번 재시도한다.
    """
    if recent:
        return await _search_recent(deps, query)
    budget_payload = {"query": query, "max_results": deps.budget.max_result_per_query}
    try:
        return SearchResultText(
            query, True, _as_text(await deps.tool.ainvoke(budget_payload))
        )
    except (TypeError, ValueError) as e:
        deps.logger.warning(
            "deep_search tool rejected max_results, retrying with query only",
            error=str(e),
        )
    except Exception as e:
        return _search_failed(deps, query, e)

    try:
        return SearchResultText(
            query, True, _as_text(await deps.tool.ainvoke({"query": query}))
        )
    except Exception as e:
        return _search_failed(deps, query, e)


def make_execute_node(deps: NodeDeps):
    async def execute_node(state: dict) -> dict:
        queries = state["pending_queries"]
        deps.logger.info(
            "deep_search execute_node", count=len(queries), iteration=state["iteration"],
        )
        results = list(await asyncio.gather(
            *[safe_search(deps, q.query, q.recent) for q in queries]
        ))
        return {
            "raw_results": results,
            "search_ok": any(r.ok for r in results),
            "query_history": state["query_history"]
            + [q.history_label for q in queries],
            "pending_queries": [],
        }

    return execute_node


# ── extract (쿼리별 병렬 LLM) ───────────────────────────────────


async def _invoke_extract(
    deps: NodeDeps, state: dict, query: str, text: str,
) -> tuple[EvidenceExtractOut | None, int]:
    user_content = (
        f"[요구 목록]\n{_describe(state['requirements'])}\n\n"
        f"[사용한 검색 쿼리]\n{query}\n\n"
        f"[검색 결과]\n{text[:deps.budget.extract_result_head]}"
    )
    try:
        out = await deps.llm.with_structured_output(EvidenceExtractOut).ainvoke([
            _system(deps, _with_current_rules(
                state["requirements"], EXTRACT_SYSTEM_PROMPT, EXTRACT_CURRENT_RULES,
            )),
            {"role": "user", "content": user_content},
        ], config={"tags": [INTERNAL_LLM_TAG]})
    except Exception as e:
        deps.logger.warning("deep_search extract failed for one query", error=str(e))
        return None, 0
    return out, sum(len(e.content) for e in out.evidence)


def _admissible(
    deps: NodeDeps,
    raw: list[tuple[EvidenceOut, bool, list[str]]],
    known: dict[str, Requirement],
) -> list[Evidence]:
    """E7: 출처 없음·저신뢰·미지의 요구를 겨냥한 근거는 폐기 (환각 방지, D6)."""
    accepted: list[Evidence] = []
    for item, recent, urls in raw:
        requirement = known.get(item.requirement_id)
        if requirement is None:
            continue
        evidence = Evidence(
            requirement_id=item.requirement_id,
            content=item.content,
            source=item.source,
            url=urls[item.result_no - 1] if 0 < item.result_no <= len(urls) else "",
            confidence=item.confidence,
            attrs=to_mapping(item.attrs),  # D19: key/value 목록 → dict
            # 값·기준일은 현재 값 요구에만 쓴다 — 일반 요구의 병합·상한은 그대로 둔다.
            value=item.value if requirement.current else "",
            as_of=item.as_of if requirement.current else "",
            recent=recent,
        )
        if CoveragePolicy.is_admissible(evidence, deps.budget):
            accepted.append(evidence)

    dropped = len(raw) - len(accepted)
    if dropped:
        deps.logger.warning("deep_search discarded evidence", dropped=dropped)
    return accepted


def make_extract_node(deps: NodeDeps):
    async def extract_node(state: dict) -> dict:
        succeeded = [r for r in state["raw_results"] if r.ok]
        if not succeeded:
            return {"new_evidence_count": 0, "extract_degraded": False}

        numbered = [number_results(r.text) for r in succeeded]
        outs = list(await asyncio.gather(
            *[
                _invoke_extract(deps, state, r.query, text)
                for r, (text, _) in zip(succeeded, numbered, strict=True)
            ]
        ))
        raw = [
            (item, result.recent, urls)
            for result, (out, _), (_, urls) in zip(
                succeeded, outs, numbered, strict=True
            )
            if out is not None
            for item in out.evidence
        ]
        fresh = _admissible(deps, raw, {r.id: r for r in state["requirements"]})
        found = [url for _, urls in numbered for url in urls if url]

        degraded = all(out is None for out, _ in outs)
        if degraded:
            deps.logger.warning("deep_search extract failed for all queries, using raw results")

        return {
            "evidence": fresh,
            "new_evidence_count": count_new_evidence(state["evidence"], fresh),
            "extract_degraded": degraded,
            "seen_urls": list(dict.fromkeys([*state.get("seen_urls", []), *found])),
            "llm_chars": state["llm_chars"] + sum(c for _, c in outs),
        }

    return extract_node


# ── evaluate (D2: 판정 + 재계획을 1콜로) ────────────────────────


async def _invoke_evaluate(
    deps: NodeDeps, state: dict, freshness: dict[str, FreshnessResult],
) -> tuple[CoverageVerdictOut | None, int]:
    history = "\n".join(f"- {q}" for q in state["query_history"]) or "없음"
    body = render_evidence_body(state["requirements"], state["evidence"], freshness)
    user_content = (
        f"[질문]\n{state['question']}\n\n"
        f"[요구 목록]\n{_describe(state['requirements'])}\n\n"
        f"[확보한 근거]\n{body}\n\n"
        f"[이전 검색 쿼리]\n{history}"
    )
    try:
        out = await deps.llm.with_structured_output(CoverageVerdictOut).ainvoke([
            _system(deps, _with_current_rules(
                state["requirements"], EVALUATE_SYSTEM_PROMPT, EVALUATE_CURRENT_RULES,
            )),
            {"role": "user", "content": user_content},
        ], config={"tags": [INTERNAL_LLM_TAG]})
    except Exception as e:
        deps.logger.warning("deep_search evaluate failed, stopping fail-open", error=str(e))
        return None, 0
    return out, len(out.retry_reason or "")


def _apply_verdict(
    requirements: list[Requirement], out: CoverageVerdictOut, unconfirmed: set[str],
) -> list[Requirement]:
    """LLM 판정을 반영하되, 최신 미확인인 현재 값 요구는 충족으로 두지 않는다 (§5.2)."""
    satisfied = {v.id for v in out.requirements if v.satisfied} - unconfirmed
    return [
        replace(r, status=CoveragePolicy.SATISFIED if r.id in satisfied else CoveragePolicy.MISSING)
        for r in requirements
    ]


def _unconfirmed_queries(
    deps: NodeDeps, state: dict, targets: set[str],
) -> list[SearchQuery]:
    """LLM이 새 쿼리를 내지 않은 최신 미확인 요구의 쿼리를 만든다 (§5.2)."""
    today = _today(deps)
    queries = [
        SearchQuery(r.id, f"{r.description} {today.year}년 {today.month}월")
        for r in state["requirements"] if r.id in targets
    ]
    history = set(state["query_history"])
    return [q for q in queries if replace(q, recent=True).history_label not in history]


def _proposed_queries(
    state: dict,
    out: CoverageVerdictOut,
    targets: set[str],
    freshness: dict[str, FreshnessResult],
) -> tuple[list[SearchQuery], int]:
    """LLM 제안 중 새 검색만 고른다. (고른 쿼리, 이력 비교 전 개수)를 반환 (E9)."""
    candidates = [
        SearchQuery(requirement_id=q.requirement_id, query=q.query.strip())
        for q in out.next_queries
        if q.requirement_id in targets and q.query.strip()
    ]
    history = {q.strip() for q in state["query_history"]}
    fresh = [
        q for q in candidates
        if replace(q, recent=q.requirement_id in freshness).history_label not in history
    ]
    return fresh, len(candidates)


def _plan_retry(
    deps: NodeDeps,
    state: dict,
    out: CoverageVerdictOut,
    requirements: list[Requirement],
    freshness: dict[str, FreshnessResult],
) -> tuple[list[SearchQuery], bool]:
    """미충족 요구만을 겨냥한 재쿼리를 고른다 (FR-08 / E9).

    최신 미확인 요구는 LLM이 can_retry=false라고 해도 검색한다
    (web-search-freshness §5.2).
    """
    unconfirmed = {rid for rid, result in freshness.items() if not result.confirmed}
    missing = set(CoveragePolicy.missing_ids(requirements))
    targets = missing if out.can_retry else missing & unconfirmed
    fresh, proposed = _proposed_queries(state, out, targets, freshness)
    if proposed and not fresh:
        deps.logger.warning(
            "deep_search replan produced duplicate queries only", count=proposed
        )
    fresh += _unconfirmed_queries(
        deps, state, unconfirmed - {q.requirement_id for q in fresh},
    )

    kept, dropped = deps.budget.truncate_queries(fresh)
    if dropped:
        deps.logger.warning("deep_search replan queries truncated", dropped=dropped)
    # 근거가 이미 있는 현재 값 요구는 최근 검색만 다시 한다.
    recent_only = {rid for rid, result in freshness.items() if result.adopted}
    expanded = _expand_recent(kept, set(freshness), recent_only)
    queries = _within_total(deps, expanded, used=len(state["query_history"]))
    return queries, bool(queries)


def _stopped(state: dict, iteration: int, reason: StopReason, chars: int = 0) -> dict:
    return {
        "pending_queries": [],
        "can_retry": False,
        "iteration": iteration,
        "stop_reason": reason.value,
        "llm_chars": state["llm_chars"] + chars,
    }


def _judge_failed(
    deps: NodeDeps, state: dict, freshness: dict[str, FreshnessResult], iteration: int,
) -> dict:
    """판정 LLM 실패 — 종료하되(D7), 최신 미확인이면 남은 회차에 더 찾는다 (FR-05)."""
    stopped = _stopped(state, iteration, StopReason.EVAL_FAILED)
    if iteration >= deps.budget.max_iteration:
        return stopped
    queries, can_retry = _plan_retry(
        deps,
        state,
        CoverageVerdictOut(can_retry=False),
        state["requirements"],
        freshness,
    )
    if not can_retry:
        return stopped
    return {**stopped, "pending_queries": queries, "can_retry": True, "stop_reason": ""}


def make_evaluate_node(deps: NodeDeps):
    async def evaluate_node(state: dict) -> dict:
        iteration = state["iteration"] + 1
        if not state["search_ok"]:
            # E4: 검색이 전부 실패했으면 판정 LLM을 호출하지 않는다.
            deps.logger.warning("deep_search all searches failed, skipping evaluate")
            return _stopped(state, iteration, StopReason.EXHAUSTED)

        freshness = _resolve_current(deps, state)
        out, chars = await _invoke_evaluate(deps, state, freshness)
        if out is None:
            return _judge_failed(deps, state, freshness, iteration)

        unconfirmed = {rid for rid, result in freshness.items() if not result.confirmed}
        requirements = _apply_verdict(state["requirements"], out, unconfirmed)
        queries, can_retry = _plan_retry(deps, state, out, requirements, freshness)
        stop = CoveragePolicy.should_stop(
            requirements=requirements,
            iteration=iteration,
            new_evidence_count=state["new_evidence_count"],
            can_retry=can_retry,
            budget=deps.budget,
        )
        return {
            "requirements": requirements,
            "pending_queries": queries,
            "can_retry": can_retry,
            "iteration": iteration,
            "stop_reason": stop.value if stop else "",
            "llm_chars": state["llm_chars"] + chars,
        }

    return evaluate_node


def route_after_evaluate(state: dict) -> str:
    """종료 사유가 정해졌으면 finalize, 아니면 다음 라운드 검색."""
    return "finalize" if state.get("stop_reason") else "execute"


# ── finalize (LLM 없음) ─────────────────────────────────────────


def _uses_raw_body(state: dict) -> bool:
    """추출된 근거가 하나도 없을 때만 원문을 쓴다 — 앞 회차 근거를 버리지 않는다."""
    if state["evidence"]:
        return False
    return not state["search_ok"] or state["extract_degraded"]


def _build_body(state: dict, freshness: dict[str, FreshnessResult]) -> str:
    if _uses_raw_body(state):
        return render_raw_body(state["raw_results"])
    return render_evidence_body(state["requirements"], state["evidence"], freshness)


def _build_notes(state: dict, freshness: dict[str, FreshnessResult]) -> list[dict]:
    """최종 답변의 기준일 보정에 쓸 정보 (web-search-freshness §3.4)."""
    raw_only = _uses_raw_body(state) and state["search_ok"]
    return [
        {
            "label": r.description,
            "value": freshness[r.id].value,
            "as_of": freshness[r.id].as_of,
            "confirmed": freshness[r.id].confirmed,
        }
        for r in state["requirements"]
        if r.id in freshness and (freshness[r.id].adopted or raw_only)
    ]


def _body_sources(
    state: dict, freshness: dict[str, FreshnessResult],
) -> list[str] | None:
    """본문에 실은 근거의 출처. 원문을 그대로 넘겼으면 알 수 없으므로 None이다."""
    if _uses_raw_body(state):
        return None
    adopted = [ev for result in freshness.values() for ev in result.adopted]
    others = [ev for ev in state["evidence"] if ev.requirement_id not in freshness]
    return list(dict.fromkeys(ev.url or ev.source for ev in [*adopted, *others]))


async def _mark_adopted(
    deps: NodeDeps, sources: list[str] | None, seen: list[str],
) -> None:
    """채택 출처 기록 (web-search-freshness §5.3). 실패해도 답변은 계속한다."""
    mark = getattr(deps.tool, "mark_adopted", None)
    if mark is None:
        return
    try:
        await mark(sources, seen)
    except Exception as e:
        deps.logger.warning("deep_search adopted sources not recorded", exception=e)


def make_finalize_node(deps: NodeDeps):
    async def finalize_node(state: dict) -> dict:
        requirements = state["requirements"]
        deps.logger.info(
            "deep_search finished",
            stop_reason=state.get("stop_reason") or "unknown",
            satisfied=CoveragePolicy.satisfied_count(requirements),
            total=len(requirements),
            iteration=state["iteration"],
        )
        freshness = _resolve_current(deps, state)
        await _mark_adopted(
            deps, _body_sources(state, freshness), state.get("seen_urls", []),
        )
        return {
            "body": _build_body(state, freshness),
            "summary": render_summary(state, freshness),
            "freshness_notes": _build_notes(state, freshness),
        }

    return finalize_node
