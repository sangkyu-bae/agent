"""AgentComposer: 자연어 요청 + 후보 도구(내부/MCP) → 에이전트 초안 LLM 조합.

nl-agent-composer D3: 역량 분해·coverage 근거·도구 선택·flow_hint·system_prompt·
이름 제안을 structured output 1회 호출로 통합한 독립 컴포넌트.
(agent-instruction-required: 레거시 자동생성 ToolSelector/PromptGenerator는 제거됨 —
자동 구성은 이 Fix 에이전트 compose 경로가 전담한다.)
"""
from pydantic import BaseModel, Field

from src.application.agent_composer.schemas import ComposeCurrentConfig
from src.application.llm_model.utility_llm_resolver import UtilityLLMResolver
from src.domain.agent_composer.policies import ComposePolicy
from src.domain.agent_composer.schemas import BuildPlan, CandidateTool
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.tool_selection.aliasing import (
    AliasBook,
    build_alias_book,
    rename_aliases_in,
    render_alias_lines,
)
from src.domain.tool_selection.schemas import ToolCandidate, ToolSource
from src.infrastructure.langsmith.langsmith import make_composer_tracer

_RUN_NAME_PREVIEW_LEN = 30


# Design Ref: wizard-tool-dependencies §2.2 — LLM 에는 번호(t1…)만 보여 주고
# 출력은 서버가 원래 id 로 되돌린다. 긴 MCP id 를 옮겨 적다 서버 UUID 를
# 틀리면(진단 3/3) 후보 밖 id 로 버려졌다. AgentComposer/AgentPlanner 공용.


def to_tool_candidate(candidate: CandidateTool) -> ToolCandidate:
    source = ToolSource.MCP if candidate.source == "mcp" else ToolSource.INTERNAL
    return ToolCandidate(
        tool_id=candidate.tool_id,
        name=candidate.name,
        description=candidate.description,
        source=source,
    )


def build_candidate_book(
    candidates: list[CandidateTool],
    max_candidates: int,
    logger: LoggerInterface,
    request_id: str,
) -> AliasBook:
    """후보 → 번호 묶음. 상한 초과분은 절단 + 경고 로그."""
    selected = candidates[:max_candidates]
    if len(candidates) > max_candidates:
        logger.warning(
            "Composer candidates truncated",
            request_id=request_id,
            total=len(candidates),
            max_candidates=max_candidates,
        )
    return build_alias_book([to_tool_candidate(c) for c in selected])


def render_candidate_book(book: AliasBook) -> str:
    return render_alias_lines(book, describe=lambda c: c.description)


def render_sub_agents_block(config: ComposeCurrentConfig) -> str:
    """현재 연결된 하위 에이전트 — sub-agent-handoff-quality §3.5 (Plan FR-09).

    Fix 탭에서 프롬프트를 고칠 때 composer·planner 가 실제 하위 구성을 몰라
    없는 "재무 담당" 등을 적었다. 목록을 주고, 없으면 담당·위임을 쓰지 않게 한다.
    """
    if not config.sub_agents:
        return (
            "\n[연결된 하위 에이전트]\n"
            "- 이 에이전트에는 연결된 하위 에이전트가 없습니다. 시스템 프롬프트에 "
            "하위 담당·위임 구성을 만들거나 언급하지 마세요.\n"
        )
    lines = "\n".join(f"- {s.name}: {s.description}" for s in config.sub_agents)
    return (
        "\n[연결된 하위 에이전트]\n"
        f"{lines}\n"
        "- 시스템 프롬프트의 담당·위임 설명은 이 목록과 일치시키세요. "
        "목록에 없는 담당을 만들거나 언급하지 마세요.\n"
    )


def build_candidates_block(
    candidates: list[CandidateTool],
    max_candidates: int,
    logger: LoggerInterface,
    request_id: str,
) -> str:
    """후보 도구 프롬프트 블록(번호 표기)."""
    return render_candidate_book(
        build_candidate_book(candidates, max_candidates, logger, request_id)
    )


def label_tool_ids(book: AliasBook, tool_ids: list[str]) -> str:
    """현재 도구·힌트 표기 — 후보면 ``[t3] 이름``, 아니면 후보 표기 그대로."""
    labels = []
    for raw in tool_ids:
        tool_id = ComposePolicy.to_candidate_tool_id(raw)
        labels.append(book.label(tool_id) or tool_id)
    return ", ".join(labels)


def resolve_tool_ids(
    book: AliasBook,
    raw_ids: list[str],
    logger: LoggerInterface,
    request_id: str,
) -> list[str]:
    """LLM 출력 번호·id → 원래 id. 이름 유일 보정이 일어나면 경고 로그."""
    outcome = book.resolve_with_name_fallback(raw_ids)
    if outcome.name_fixed:
        logger.warning(
            "Tool id name-fixed",
            request_id=request_id,
            fixed=[f"{raw} -> {target}" for raw, target in outcome.name_fixed],
        )
    return [str(i) for i in outcome.ids]


class _CapabilityOutput(BaseModel):
    """요청에서 분해한 단위 역량과 매칭 근거."""

    capability: str = Field(description="요청에서 분해한 단위 역량")
    matched_tool_ids: list[str] = Field(
        description="이 역량을 커버하는 후보 도구 번호(t1 등) 목록. 커버 불가면 빈 배열"
    )
    reason: str = Field(description="매칭 근거 또는 커버 불가 사유")
    suggestion: str = Field("", description="커버 불가 시 대안(예: 특정 MCP 서버 등록)")


class _WorkerOutput(BaseModel):
    tool_id: str = Field(description="후보 도구 목록의 번호(t1, t2 …) 그대로")
    worker_id: str = Field(description="snake_case 워커 이름 e.g. search_worker")
    description: str = Field(description="이 워커가 담당하는 역할")
    sort_order: int = Field(description="실행 순서 (0부터 시작)")
    instruction: str = Field(
        "",
        description=(
            "이 도구의 사용 지침 — 언제 사용하는지, 어떤 입력으로 호출하는지, "
            "주의사항 (한국어 2~4문장, 300자 이내)"
        ),
    )


class _ComposeOutput(BaseModel):
    capabilities: list[_CapabilityOutput]
    workers: list[_WorkerOutput]
    flow_hint: str = Field(description="워커 실행 순서 설명 (1~2 문장)")
    system_prompt: str = Field(
        description="에이전트 시스템 프롬프트 (한국어, 2000자 이내)"
    )
    agent_name: str = Field(description="에이전트 이름 제안 (간결한 한국어)")
    notes: str = Field("", description="조합 근거·대체 선택·주의사항 요약")


class AgentComposer:
    """LLM 1회 호출로 에이전트 초안을 조합한다."""

    _SYSTEM_PROMPT = """\
당신은 AI 에이전트 설계 전문가입니다. 사용자의 요청을 단위 역량(capability)으로
분해하고, 아래 후보 도구만으로 에이전트를 설계하세요.

[후보 도구]
{candidates_block}

[규칙]
- 도구는 후보 목록의 번호(t1, t2 …)로만 가리키세요. workers의 tool_id와
  matched_tool_ids에 번호를 쓰고, 번호를 새로 만들거나 도구를 지어내지 마세요.
- 각 역량마다 matched_tool_ids를 반드시 인용하세요. 커버할 후보가 없으면
  matched_tool_ids를 빈 배열로 두고 reason에 사유, suggestion에 대안을 쓰세요.
- workers에는 matched_tool_ids에 인용된 도구만 포함하세요.
- 요청이 후보 도구와 전혀 무관하면 workers를 빈 배열로 두세요.
- 각 worker의 instruction 필드에 해당 도구의 사용 지침을 한국어 2~4문장으로 쓰세요:
  언제 사용하는지, 어떤 입력으로 호출하는지, 주의사항.
- system_prompt는 한국어로 작성하세요:
  1) 에이전트 목적 (1~2문장)
  2) [역할] 섹션: 각 워커의 역할과 언제 사용하는지
  3) [도구 지침] 섹션: 각 도구의 사용 시점·호출 방법·주의사항
     (workers의 instruction과 일관되게)
  4) [동작 원칙] 섹션: 실행 순서, 응답 언어, 주의사항
- worker_id는 snake_case, sort_order는 0부터 시작하는 정수입니다.
"""

    # fix-agent-composer: 증분 수정 시 현재 설정 블록 (current_config 있을 때만 부착)
    _CURRENT_CONFIG_BLOCK = """
[현재 에이전트 설정]
- 이름: {name}
- 사용 중 도구: {tools}
- 시스템 프롬프트:
{system_prompt}

[증분 수정 규칙]
- 위 설정은 사용자가 이미 구성한 상태입니다. 사용자의 요청에서 명시적으로
  요구된 변경만 적용하고, 나머지 설정(도구 구성, 프롬프트의 목적·방향)은 유지하세요.
- 유지할 기존 도구도 workers에 반드시 포함하세요 (번호로, 누락하면 해제로 처리됩니다).
- system_prompt는 기존 내용을 바탕으로 요청된 변경만 반영해 다시 작성하세요.
"""

    # fix-agent-planner-hitl: Planner 계획 블록 (plan 있을 때만 부착)
    _PLAN_BLOCK = """
[빌드 계획]
- 요구 요약: {requirement_summary}
{tool_hint_lines}
- 계획: {plan_summary}

[계획 준수 규칙]
- 위 계획을 따르되, 후보 목록에 없는 도구는 여전히 사용 금지입니다.
- 계획과 사용자의 명시적 최신 요청이 충돌하면 사용자 요청이 우선입니다.
"""

    def __init__(
        self,
        llm_resolver: UtilityLLMResolver,
        logger: LoggerInterface,
        max_candidates: int = 100,
    ) -> None:
        # Design Ref: llm-routing-hardcoded-openai §2.1 — 모델은 호출 시점에
        # 관리자 설정(UtilityLLMProvider)에서 해석한다.
        # 구조화 체인은 같은 모델이면 재사용.
        self._llm_resolver = llm_resolver
        self._logger = logger
        self._max_candidates = max_candidates

    async def compose(
        self,
        user_request: str,
        candidates: list[CandidateTool],
        request_id: str,
        current_config: ComposeCurrentConfig | None = None,
        history: list[dict] | None = None,
        plan: BuildPlan | None = None,
    ) -> _ComposeOutput:
        """자연어 요청 + 후보 도구 (+ 현재 설정/이전 대화/빌드 계획) → 초안.

        history는 호출부(use case)가 ComposePolicy.clamp_history로 절단한
        {role, content} dict 목록이다. plan은 Planner가 확정한 빌드 계획으로,
        None이면 기존 단발 compose와 완전히 동일하게 동작한다.
        """
        self._logger.info(
            "AgentComposer start",
            request_id=request_id,
            candidate_count=len(candidates),
            has_current_config=current_config is not None,
            history_turns=len(history) if history else 0,
            has_plan=plan is not None,
        )
        try:
            book = build_candidate_book(
                candidates, self._max_candidates, self._logger, request_id
            )
            system = self._SYSTEM_PROMPT.format(
                candidates_block=render_candidate_book(book)
            )
            if current_config is not None:
                system += self._build_current_config_block(current_config, book)
            if plan is not None:
                system += self._build_plan_block(plan, book)
            messages: list[dict] = [{"role": "system", "content": system}]
            messages += history or []
            messages.append({"role": "user", "content": user_request})
            config = self._build_trace_config(
                user_request, request_id, current_config
            )
            # Plan SC-1: 관리자 설정 모델로 호출
            chain = await self._llm_resolver.structured(_ComposeOutput, request_id)
            output: _ComposeOutput = await chain.ainvoke(messages, config=config)
            self._resolve_output(output, book, request_id)
            self._logger.info(
                "AgentComposer done",
                request_id=request_id,
                agent_name=output.agent_name,
                worker_count=len(output.workers),
                capability_count=len(output.capabilities),
            )
            return output
        except Exception as e:
            self._logger.error(
                "AgentComposer failed", exception=e, request_id=request_id
            )
            raise

    def _build_trace_config(
        self,
        user_request: str,
        request_id: str,
        current_config: ComposeCurrentConfig | None,
    ) -> dict:
        """LangSmith 추적 config — 프로젝트 'agent-composer'에 이름으로 추적.

        run_name: 수정 요청이면 기존 에이전트명, 신규면 요청 앞부분 프리뷰.
        tracer가 None(API 키 없음)이면 callbacks 미설정 — 본 흐름 영향 없음.
        """
        name = (current_config.name or "").strip() if current_config else ""
        if not name:
            name = " ".join(user_request.split())[:_RUN_NAME_PREVIEW_LEN]
        tags = ["agent-composer"]
        config: dict = {
            "run_name": f"compose:{name}",
            "tags": tags,
            "metadata": {
                "request_id": request_id,
                "has_current_config": current_config is not None,
            },
        }
        tracer = make_composer_tracer(tags=tags)
        if tracer is not None:
            config["callbacks"] = [tracer]
        return config

    def _resolve_output(
        self, output: _ComposeOutput, book: AliasBook, request_id: str
    ) -> None:
        """번호 출력을 원래 id 로 (제자리). 후보 밖 값은 그대로 — 검증은 use case.

        id 해석 뒤 자유 문장(시스템 프롬프트·흐름·설명)의 번호를 도구 이름으로
        바꾼다 — 번호는 이 요청의 프롬프트 밖에서 의미가 없다(module-5 실측).
        """
        ids = resolve_tool_ids(
            book, [w.tool_id for w in output.workers], self._logger, request_id
        )
        for worker, tool_id in zip(output.workers, ids):
            worker.tool_id = tool_id
        for cap in output.capabilities:
            cap.matched_tool_ids = resolve_tool_ids(
                book, cap.matched_tool_ids, self._logger, request_id
            )
        rename_aliases_in(book, output)

    def _build_current_config_block(
        self, config: ComposeCurrentConfig, book: AliasBook
    ) -> str:
        """현재 폼 스냅샷을 증분 수정 컨텍스트 블록으로 변환.

        builder-doc-type-guard §2.1: 폼은 카탈로그 표기(`internal:x`)를 보낸다.
        후보 목록과 같은 표기로 보여 줘야 LLM 이 그 표기를 돌려주지 않는다.
        """
        return self._CURRENT_CONFIG_BLOCK.format(
            name=config.name or "(미정)",
            tools=label_tool_ids(book, config.tool_ids) or "(없음)",
            system_prompt=config.system_prompt or "(없음)",
        ) + render_sub_agents_block(config)

    def _build_plan_block(self, plan: BuildPlan, book: AliasBook) -> str:
        """Planner 빌드 계획을 프롬프트 블록으로 변환 (fix-agent-planner-hitl)."""
        hint_lines = "\n".join(
            f"- 역량→도구 방향: {h.capability}: "
            f"{label_tool_ids(book, h.suggested_tool_ids) or '(제안 없음)'}"
            + (f" ({h.note})" if h.note else "")
            for h in plan.tool_hints
        )
        return self._PLAN_BLOCK.format(
            requirement_summary=plan.requirement_summary,
            tool_hint_lines=hint_lines,
            plan_summary=plan.plan_summary,
        )
