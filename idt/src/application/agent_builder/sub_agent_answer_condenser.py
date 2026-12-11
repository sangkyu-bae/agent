"""SubAgentAnswerCondenser: 하위 에이전트 결과를 부모에 넘기기 전에 줄인다.

Design Ref: sub-agent-handoff-quality §3.3 — 하위 결과는 부모 대화 기록에
AIMessage 로 남아 이후 모든 부모 LLM 호출 입력에 실린다. 상한을 넘을 때만
보조 LLM 으로 요약하고, 요약이 수치를 지어내거나(수치 대조) 실패·지연되면
결정적 자르기(담당별 앞·뒤 보존)로 대체한다. 실행은 멈추지 않는다.

- raw: 상한 이하 — 원문 그대로(기존 동작)
- summary: 요약 성공·수치 대조 통과·상한 이내
- cut: 그 밖의 모든 경우(EvidenceBudgetPolicy)
"""
import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage

from src.application.agent_builder.message_content import message_text
from src.application.agent_run.purpose_scope import purpose_scope
from src.application.llm_model.utility_llm_resolver import UtilityLLMResolver
from src.domain.agent_builder.evidence_budget_policy import (
    EvidenceBudgetPolicy,
    EvidenceItem,
)
from src.domain.agent_builder.numeric_fidelity import NumericFidelityPolicy
from src.domain.agent_run.value_objects import RunPurpose
from src.domain.hallucination.grounding import INTERNAL_LLM_TAG
from src.domain.logging.interfaces.logger_interface import LoggerInterface

Mode = Literal["raw", "summary", "cut"]

_SYSTEM_PROMPT = (
    "하위 담당 에이전트들의 작업 결과를, 상위 에이전트가 보고서를 쓸 때 쓸 수 "
    "있게 줄인다.\n"
    "- 숫자·날짜·종목코드·회사명·고유명사·출처(URL·문서명)는 원문 표기 그대로 옮긴다.\n"
    "- 원문에 없는 수치를 만들지 않는다. 단위를 바꾸거나 반올림하지 않는다.\n"
    "- 개수·합계·비율·기간처럼 원문에 적히지 않은 값을 새로 계산해 쓰지 않는다.\n"
    "- 담당별 머리말 [이름] 을 유지한다.\n"
    "- {max_chars}자 이내로 쓴다. 설명·인사말 없이 결과만 쓴다."
)


@dataclass(frozen=True)
class CondensedAnswer:
    text: str
    mode: Mode
    reason: str
    original_chars: int


class _SummaryRejectedError(Exception):
    def __init__(self, reason: str, invented_count: int = 0) -> None:
        super().__init__(reason)
        self.reason = reason
        self.invented_count = invented_count


class SubAgentAnswerCondenser:
    def __init__(
        self,
        resolver: UtilityLLMResolver,
        logger: LoggerInterface,
        *,
        max_chars: int = 12000,
        timeout_s: float = 30.0,
    ) -> None:
        self._resolver = resolver
        self._logger = logger
        self._max_chars = max_chars
        self._timeout_s = timeout_s
        self._budget = EvidenceBudgetPolicy(max_chars=max_chars)

    async def condense(
        self,
        answer: str,
        parts: Sequence[tuple[str, str]],
        worker_id: str,
        request_id: str,
    ) -> CondensedAnswer:
        """Plan SC-2~SC-4: 상한 이하 원문, 초과 시 요약, 위반·실패 시 결정적 자르기."""
        if len(answer) <= self._max_chars:
            return CondensedAnswer(answer, "raw", "", len(answer))
        try:
            summary = await self._summarize(answer, request_id)
            self._validate(answer, summary)
        except _SummaryRejectedError as rejected:
            return self._cut(answer, parts, worker_id, request_id,
                             rejected.reason, invented_count=rejected.invented_count)
        except TimeoutError as e:
            return self._cut(answer, parts, worker_id, request_id, "timeout", error=e)
        except Exception as e:
            return self._cut(answer, parts, worker_id, request_id, "error", error=e)
        result = CondensedAnswer(summary, "summary", "", len(answer))
        self._log(result, worker_id, request_id)
        return result

    async def _summarize(self, answer: str, request_id: str) -> str:
        llm = await self._resolver.llm(request_id)
        messages = [
            SystemMessage(content=_SYSTEM_PROMPT.format(max_chars=self._max_chars)),
            HumanMessage(content=answer),
        ]
        # FR-07: 내부 호출 — 사용자 채팅 스트림에 흐르지 않게 태그를 단다.
        # Analysis G-3: 비용은 감싸는 노드(supervisor)가 아니라 summarizer 로 기록.
        with purpose_scope(RunPurpose.SUMMARIZER):
            response = await asyncio.wait_for(
                llm.ainvoke(
                    messages,
                    config={
                        "tags": [INTERNAL_LLM_TAG],
                        "run_name": "sub_agent_answer_condense",
                    },
                ),
                timeout=self._timeout_s,
            )
        return message_text(response).strip()

    def _validate(self, source: str, summary: str) -> None:
        if not summary:
            raise _SummaryRejectedError("empty_summary")
        if len(summary) > self._max_chars:
            raise _SummaryRejectedError("summary_too_long")
        invented = NumericFidelityPolicy.invented(source, summary)
        if invented:
            # Plan SC-3: 원문에 없는 수치 → 요약을 버린다.
            raise _SummaryRejectedError(
                "invented_numbers", invented_count=len(invented)
            )

    def _cut(
        self,
        answer: str,
        parts: Sequence[tuple[str, str]],
        worker_id: str,
        request_id: str,
        reason: str,
        *,
        invented_count: int = 0,
        error: Exception | None = None,
    ) -> CondensedAnswer:
        items = [EvidenceItem(name, body) for name, body in parts] or [
            EvidenceItem(worker_id, answer)
        ]
        text = self._budget.render(items).text
        result = CondensedAnswer(text, "cut", reason, len(answer))
        self._logger.warning(
            "Sub-agent answer summary rejected — using deterministic cut",
            request_id=request_id,
            worker_id=worker_id,
            reason=reason,
            invented_count=invented_count,
            original_chars=len(answer),
            result_chars=len(text),
            **({"exception": error} if error is not None else {}),
        )
        return result

    def _log(self, result: CondensedAnswer, worker_id: str, request_id: str) -> None:
        # FR-10: 글자 수·모드만 — 본문은 남기지 않는다.
        self._logger.info(
            "Sub-agent answer condensed",
            request_id=request_id,
            worker_id=worker_id,
            mode=result.mode,
            original_chars=result.original_chars,
            result_chars=len(result.text),
        )
