"""역할 분담 계획 LLM 어댑터 — wizard-role-subagents Design §2.3, §6.

RolePlannerPort 구현. LLM 1회로 담당별 이름·역할·도구·지침 초안을 받는다.
포트 계약대로 예외를 던지지 않는다 — 실패는 degraded 결과로 돌려준다.
도구 배분의 최종 검증(확정 도구 안·결과물 도구 부모·최대 3)은 domain
RoleSplitPolicy 가 한다. 여기서는 응답 모양만 걸러 낸다.
"""

import asyncio
import json
import re
from collections.abc import Sequence
from dataclasses import replace

from src.domain.agent_create_pipeline.interfaces import RolePlannerPort
from src.domain.agent_create_pipeline.roles import (
    RoleDraft,
    RolePlannerResult,
    RoleSplitMode,
)
from src.domain.llm.interfaces import LLMFactoryInterface
from src.domain.llm.message_content import coerce_message_text
from src.domain.llm_model.entity import LlmModel
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.tool_selection.aliasing import (
    AliasBook,
    build_alias_book,
    rename_aliases_in_text,
    render_alias_lines,
)
from src.domain.tool_selection.schemas import ToolCandidate

DEFAULT_TIMEOUT_SEC = 30.0
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")
_DESCRIPTION_PREVIEW = 160

ROLE_PLANNER_SYSTEM_PROMPT = "\n".join(
    (
        "너는 업무 에이전트를 담당별 하위 에이전트로 나누는 설계자다.",
        "사용자 요청과 확정된 도구 목록을 보고, 일을 담당 2~3개로 나눈다.",
        "",
        "규칙:",
        "- 각 담당은 서로 다른 일을 맡고, 도구는 아래 목록의 번호(t1, t2 …)로만",
        "  가리킨다. 번호를 새로 만들지 않는다.",
        "- [이미 맡은 기존 에이전트]가 있으면 그 일은 담당으로 만들지 않는다",
        "  (이미 하위 에이전트로 붙는다).",
        "  한 도구는 한 담당에만 준다.",
        "- 보고서·엑셀·발표자료·이미지 같은 결과물을 만드는 일은 담당으로 만들지",
        "  않는다(상위 에이전트가 맡는다).",
        "- 사용자가 담당을 직접 말했으면 그 구분을 따른다. 결과물 담당은 빼고,",
        "  4개 이상이면 비슷한 것을 합친다.",
        "- instruction 은 그 담당 에이전트의 지침이다. 무엇을 조사·분석해 어떤",
        "  형태로 돌려줄지 5~10줄로 구체적으로 쓴다. 도구 입력값에 필요한 형식",
        "  (예: 종목코드)이 있으면 그 점을 적는다.",
        "  추측한 사실을 지어내지 말라고 적는다.",
        '- name 은 "○○ 담당" 형태로 짧게, description 은 상위 에이전트가 일을',
        "  맡길 때 볼 한 문장으로 쓴다.",
        "",
        "JSON 하나만 출력한다:",
        '{"roles": [{"name": "...", "description": "...",',
        ' "tool_ids": ["t1"], "instruction": "..."}]}',
    )
)


class LLMRolePlanner(RolePlannerPort):
    def __init__(
        self,
        llm_factory: LLMFactoryInterface,
        llm_model: LlmModel,
        logger: LoggerInterface,
        timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    ) -> None:
        self._llm_factory = llm_factory
        self._llm_model = llm_model
        self._logger = logger
        self._timeout_sec = timeout_sec

    async def plan(
        self,
        *,
        user_request: str,
        mode: RoleSplitMode,
        candidates: Sequence[ToolCandidate],
        request_id: str,
        covered: Sequence[tuple[str, str]] = (),
    ) -> RolePlannerResult:
        # Design Ref: wizard-tool-dependencies §2.1 — 번호로 보여 주고 되돌린다.
        book = build_alias_book(candidates)
        try:
            raw = await asyncio.wait_for(
                self._invoke(user_request, mode, book, covered), self._timeout_sec
            )
        except TimeoutError:
            self._logger.warning(
                "Role planner timed out",
                request_id=request_id,
                timeout_sec=self._timeout_sec,
            )
            return RolePlannerResult(degraded=True, reason="역할 계획 시간 초과")
        except Exception as exc:
            self._logger.warning(
                "Role planner LLM call failed",
                request_id=request_id,
                exception=exc,
            )
            return RolePlannerResult(degraded=True, reason="역할 계획 호출 실패")
        return self._parse(raw, book, request_id)

    async def _invoke(
        self,
        user_request: str,
        mode: RoleSplitMode,
        book: AliasBook,
        covered: Sequence[tuple[str, str]] = (),
    ) -> str:
        llm = self._llm_factory.create(self._llm_model, temperature=0)
        messages = [
            ("system", ROLE_PLANNER_SYSTEM_PROMPT),
            ("user", build_user_prompt(user_request, mode, book, covered)),
        ]
        response = await llm.ainvoke(messages)
        return coerce_message_text(getattr(response, "content", ""))

    def _parse(
        self, raw: str, book: AliasBook, request_id: str
    ) -> RolePlannerResult:
        try:
            data = json.loads(_FENCE.sub("", raw.strip()))
            items = data["roles"]
            if not isinstance(items, list):
                raise ValueError("roles is not a list")
        except (ValueError, KeyError, TypeError) as exc:
            self._logger.warning(
                "Role planner response parse failed",
                request_id=request_id,
                exception=exc,
                raw_preview=raw[:200],
            )
            return RolePlannerResult(degraded=True, reason="역할 계획 응답 해석 실패")
        # 번호는 프롬프트 안에서만 의미가 있다 — 문장 속 번호는 도구 이름으로
        # (wizard-tool-dependencies module-5 실측: 지침에 "t6 도구" 가 남았다)
        drafts = tuple(
            replace(
                d,
                tool_ids=self._resolve(book, d.tool_ids, request_id),
                name=rename_aliases_in_text(book, d.name),
                description=rename_aliases_in_text(book, d.description),
                instruction=rename_aliases_in_text(book, d.instruction),
            )
            for d in (_to_draft(item) for item in items)
            if d
        )
        return RolePlannerResult(drafts=drafts)

    def _resolve(
        self, book: AliasBook, raw_ids: tuple[str, ...], request_id: str
    ) -> tuple[str, ...]:
        outcome = book.resolve_with_name_fallback(raw_ids)
        if outcome.name_fixed:
            self._logger.warning(
                "Tool id name-fixed",
                request_id=request_id,
                fixed=[f"{raw} -> {target}" for raw, target in outcome.name_fixed],
            )
        return tuple(str(i) for i in outcome.ids)


class NullRolePlanner(RolePlannerPort):
    """LLM 미구성 시 강하 — 분할 없이 진행한다."""

    async def plan(self, *, user_request, mode, candidates, request_id, covered=()):
        return RolePlannerResult(degraded=True, reason="역할 계획 LLM 미구성")


def build_user_prompt(
    user_request: str,
    mode: RoleSplitMode,
    book: AliasBook,
    covered: Sequence[tuple[str, str]] = (),
) -> str:
    tools = render_alias_lines(book, describe=lambda c: _preview(c.description))
    hint = (
        "사용자가 담당 분담을 직접 요청했다."
        if mode is RoleSplitMode.EXPLICIT
        else (
            "사용자가 분담을 말하지는 않았다. "
            "도구 출처·단계가 자연스럽게 갈리는 경우에만 나눈다."
        )
    )
    prompt = f"[요청]\n{user_request}\n\n[상황]\n{hint}\n\n[확정 도구]\n{tools}"
    if not covered:
        return prompt
    # wizard-existing-subagent-recommend FR-07: 기존 에이전트가 이미 맡은 일
    done = "\n".join(f"- {name}: {task}" for name, task in covered)
    return f"{prompt}\n\n[이미 맡은 기존 에이전트]\n{done}"


def _preview(description: str | None) -> str:
    return (description or "").strip()[:_DESCRIPTION_PREVIEW]


def _to_draft(item: object) -> RoleDraft | None:
    if not isinstance(item, dict):
        return None
    tools = item.get("tool_ids")
    if not isinstance(tools, list):
        return None
    fields = [item.get(k) for k in ("name", "description", "instruction")]
    if not all(isinstance(f, str) for f in fields):
        return None
    name, description, instruction = fields
    return RoleDraft(
        name=name,
        description=description,
        instruction=instruction,
        tool_ids=tuple(t for t in tools if isinstance(t, str)),
    )
