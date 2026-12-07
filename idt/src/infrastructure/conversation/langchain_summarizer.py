"""LangChain 기반 대화 히스토리 요약기 구현."""
from collections.abc import Callable
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from src.application.conversation.interfaces import ConversationSummarizerInterface
from src.application.llm_model.utility_llm_resolver import UtilityLLMResolver
from src.domain.conversation.entities import ConversationMessage
from src.domain.llm.interfaces import UtilityLLMProviderPort
from src.domain.llm.message_content import coerce_message_text
from src.domain.logging.interfaces.logger_interface import LoggerInterface

_SYSTEM_PROMPT = (
    "당신은 대화 내용을 사실 중심으로 요약하는 전문가입니다.\n"
    "요약 규칙:\n"
    "- 결정사항, 사용자 의도, 중요한 제약을 포함\n"
    "- 질문/답변 형식 금지\n"
    "- 간결하고 명확한 문장으로 작성\n"
    "아래 대화를 요약하세요."
)


class LangChainSummarizer(ConversationSummarizerInterface):
    """ChatOpenAI를 활용한 대화 히스토리 요약기."""

    def __init__(
        self,
        model_name: str,
        api_key: str,
        logger: LoggerInterface,
        llm_guard: Callable[[Any], Any] | None = None,
        llm_provider: UtilityLLMProviderPort | None = None,
    ) -> None:
        # llm-routing-hardcoded-openai §2.1: 보조 LLM 공급자(관리자 설정 모델)를
        # 호출 시점에 먼저 쓴다. 공급자 모델은 이미 PII 가드를 거친 모델이다.
        # 공급자가 없거나 모델을 못 주면 아래 폴백 ChatOpenAI 를 처음 한 번만 만든다.
        def _fallback() -> Any:
            # pii-masking-integration §11.1: 대화 원문이 들어가는 외부 LLM 호출 —
            # llm_guard(PII 프록시)가 주입되면 감싼다.
            llm = ChatOpenAI(model=model_name, api_key=api_key, temperature=0)
            return llm_guard(llm) if llm_guard is not None else llm

        self._resolver = UtilityLLMResolver(
            llm_provider,
            _fallback,
            logger,
            purpose="conversation_summarizer",
            warn_on_fallback=llm_provider is not None,
        )
        self._logger = logger

    async def summarize(
        self,
        messages: list[ConversationMessage],
        request_id: str,
    ) -> str:
        self._logger.info(
            "LangChainSummarizer started",
            request_id=request_id,
            message_count=len(messages),
        )
        try:
            conversation_text = "\n".join(
                f"[{msg.role.value}] {msg.content}" for msg in messages
            )
            lc_messages = [
                SystemMessage(content=_SYSTEM_PROMPT),
                HumanMessage(content=conversation_text),
            ]
            response = await (await self._resolver.llm(request_id)).ainvoke(
                lc_messages
            )
            summary = coerce_message_text(response.content)
            self._logger.info(
                "LangChainSummarizer completed",
                request_id=request_id,
            )
            return summary
        except Exception as e:
            self._logger.error(
                "LangChainSummarizer failed",
                exception=e,
                request_id=request_id,
            )
            raise
