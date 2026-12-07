"""LangChain 기반 대화 LLM 구현."""
from collections.abc import Callable
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from src.application.conversation.interfaces import ConversationLLMInterface
from src.application.llm_model.utility_llm_resolver import UtilityLLMResolver
from src.domain.llm.interfaces import UtilityLLMProviderPort
from src.domain.llm.message_content import coerce_message_text
from src.domain.logging.interfaces.logger_interface import LoggerInterface


def _to_lc_message(msg: dict):
    role = msg.get("role", "user")
    content = msg.get("content", "")
    if role == "system":
        return SystemMessage(content=content)
    if role == "assistant":
        return AIMessage(content=content)
    return HumanMessage(content=content)


class LangChainConversationLLM(ConversationLLMInterface):
    """ChatOpenAI를 활용한 대화 LLM."""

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
            purpose="conversation_llm",
            warn_on_fallback=llm_provider is not None,
        )
        self._logger = logger

    async def generate(
        self,
        messages: list[dict],
        request_id: str,
    ) -> str:
        self._logger.info(
            "LangChainConversationLLM generate started",
            request_id=request_id,
            message_count=len(messages),
        )
        try:
            lc_messages = [_to_lc_message(m) for m in messages]
            response = await (await self._resolver.llm(request_id)).ainvoke(
                lc_messages
            )
            answer = coerce_message_text(response.content)
            self._logger.info(
                "LangChainConversationLLM generate completed",
                request_id=request_id,
            )
            return answer
        except Exception as e:
            self._logger.error(
                "LangChainConversationLLM generate failed",
                exception=e,
                request_id=request_id,
            )
            raise
