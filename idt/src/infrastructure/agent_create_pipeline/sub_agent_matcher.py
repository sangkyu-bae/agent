"""기존 에이전트 하위 매칭 LLM 어댑터.

Design Ref: wizard-existing-subagent-recommend §2.1, §4.2.

SubAgentMatcherPort 구현. 요청 문장과 접근 가능한 기존 에이전트의 이름·설명만
LLM 1회에 보여 주고, 맞는 후보를 번호(a1…)와 맡길 일로 받는다.
포트 계약대로 예외를 던지지 않는다 — 실패는 degraded 결과로 돌려준다.
번호 → id 되돌림·상한은 domain SubAgentMatchPolicy 가 한다.

파이프라인 LLM 호출은 채팅 스트림을 타지 않으므로 역할 계획기와 같게 태그
없이 호출한다(Design §10.4).
"""

import asyncio
import json
import re
from collections.abc import Sequence

from src.domain.agent_create_pipeline.interfaces import SubAgentMatcherPort
from src.domain.agent_create_pipeline.sub_agent_match import (
    AliasBook,
    SubAgentCandidateRef,
    SubAgentMatchPolicy,
    SubAgentMatchResult,
    SubAgentPick,
)
from src.domain.llm.interfaces import LLMFactoryInterface
from src.domain.llm.message_content import coerce_message_text
from src.domain.llm_model.entity import LlmModel
from src.domain.logging.interfaces.logger_interface import LoggerInterface

DEFAULT_TIMEOUT_SEC = 20.0
_REASON_TIMEOUT = "기존 에이전트 매칭 시간 초과"
_REASON_FAILED = "기존 에이전트 매칭 호출 실패"
_REASON_PARSE = "기존 에이전트 매칭 응답 해석 실패"
_REASON_UNSET = "기존 에이전트 매칭 LLM 미구성"
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")

SUB_AGENT_MATCHER_SYSTEM_PROMPT = "\n".join(
    (
        "너는 새로 만들 업무 에이전트에 하위 에이전트로 붙일 기존 에이전트를 고른다.",
        "사용자 요청과 기존 에이전트 목록(번호·이름·설명)을 본다.",
        "",
        "규칙:",
        "- 기존 에이전트의 이름·설명만 보고 판단한다.",
        "  설명에 없는 능력을 추측하지 않는다.",
        "- 요청 안의 일 가운데 그 에이전트가 맡을 일이 분명할 때만 고른다.",
        "- 맞는 에이전트가 없으면 빈 목록을 낸다. 억지로 고르지 않는다.",
        f"- 최대 {SubAgentMatchPolicy.MAX_SUGGESTIONS}개. 목록의 번호(a1, a2 …)로만"
        " 가리킨다. 번호를 새로 만들지 않는다.",
        "- task 는 그 에이전트에게 맡길 일을 한 문장으로 쓴다.",
        "",
        "JSON 하나만 출력한다:",
        '{"matches": [{"id": "a1", "task": "..."}]}',
        '맞는 것이 없으면: {"matches": []}',
    )
)


class LLMSubAgentMatcher(SubAgentMatcherPort):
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

    async def match(
        self,
        *,
        user_request: str,
        candidates: Sequence[SubAgentCandidateRef],
        request_id: str,
    ) -> SubAgentMatchResult:
        if not candidates:
            return SubAgentMatchResult()
        book = SubAgentMatchPolicy.alias_book(candidates)
        try:
            raw = await asyncio.wait_for(
                self._invoke(user_request, book), self._timeout_sec
            )
        except TimeoutError:
            self._logger.warning(
                "Sub-agent matcher timed out",
                request_id=request_id,
                timeout_sec=self._timeout_sec,
            )
            return SubAgentMatchResult(degraded=True, reason=_REASON_TIMEOUT)
        except Exception as exc:
            self._logger.warning(
                "Sub-agent matcher LLM call failed",
                request_id=request_id,
                exception=exc,
            )
            return SubAgentMatchResult(degraded=True, reason=_REASON_FAILED)
        return self._parse(raw, request_id)

    async def _invoke(self, user_request: str, book: AliasBook) -> str:
        llm = self._llm_factory.create(self._llm_model, temperature=0)
        messages = [
            ("system", SUB_AGENT_MATCHER_SYSTEM_PROMPT),
            ("user", build_user_prompt(user_request, book)),
        ]
        response = await llm.ainvoke(messages)
        return coerce_message_text(getattr(response, "content", ""))

    def _parse(self, raw: str, request_id: str) -> SubAgentMatchResult:
        try:
            data = json.loads(_FENCE.sub("", raw.strip()))
            items = data["matches"]
            if not isinstance(items, list):
                raise ValueError("matches is not a list")
        except (ValueError, KeyError, TypeError) as exc:
            self._logger.warning(
                "Sub-agent matcher response parse failed",
                request_id=request_id,
                exception=exc,
                raw_preview=raw[:200],
            )
            return SubAgentMatchResult(degraded=True, reason=_REASON_PARSE)
        picks = tuple(p for p in (_to_pick(item) for item in items) if p)
        return SubAgentMatchResult(picks=picks)


class NullSubAgentMatcher(SubAgentMatcherPort):
    """LLM 미구성 시 강하 — 추천 없이 진행한다."""

    async def match(self, *, user_request, candidates, request_id):
        return SubAgentMatchResult(degraded=True, reason=_REASON_UNSET)


def build_user_prompt(user_request: str, book: AliasBook) -> str:
    lines = "\n".join(
        f"[{alias}] {cand.name} — {_preview(cand.description)}"
        for alias, cand in book
    )
    return f"[요청]\n{user_request}\n\n[기존 에이전트]\n{lines}"


def _preview(description: str | None) -> str:
    return (description or "").strip()[: SubAgentMatchPolicy.DESCRIPTION_PREVIEW]


def _to_pick(item: object) -> SubAgentPick | None:
    if not isinstance(item, dict):
        return None
    alias, task = item.get("id"), item.get("task")
    if not isinstance(alias, str) or not isinstance(task, str):
        return None
    return SubAgentPick(alias=alias, task=task)
