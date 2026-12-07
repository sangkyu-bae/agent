"""UtilityLLMResolver: 보조 LLM 을 호출 시점에 해석한다.

Design Ref: llm-routing-hardcoded-openai §3.1 — 공급자(관리자 설정 모델)를
먼저 쓰고, 공급자가 모델을 주지 못하면 폴백 모델을 처음 한 번만 만들어 쓴다.
폴백할 때마다 warning 을 남겨 조용한 공급자 우회를 관측할 수 있게 한다.

폴백 모델 생성(ChatOpenAI 등)은 호출부가 ``fallback_factory`` 로 넘긴다 —
application 레이어가 특정 공급자 SDK 를 import 하지 않기 위함이다.
"""
from collections.abc import Callable
from typing import Any

from src.domain.llm.interfaces import UtilityLLMProviderPort
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class UtilityLLMResolver:
    """공급자 우선 → 지연 폴백 + 구조화 출력 체인 재사용."""

    def __init__(
        self,
        provider: UtilityLLMProviderPort | None,
        fallback_factory: Callable[[], Any] | None,
        logger: LoggerInterface,
        purpose: str,
        temperature: float = 0.0,
        *,
        warn_on_fallback: bool = True,
    ) -> None:
        self._provider = provider
        self._fallback_factory = fallback_factory
        self._logger = logger
        self._purpose = purpose
        self._temperature = temperature
        self._warn_on_fallback = warn_on_fallback
        self._fallback: Any | None = None
        # Act-1 G-1: 스키마별 (모델, 체인) — composer·planner 가 공유해도 재사용
        self._chains: dict[type, tuple[Any, Any]] = {}

    @classmethod
    def fixed(
        cls, llm: Any, logger: LoggerInterface, purpose: str
    ) -> "UtilityLLMResolver":
        """공급자 없이 항상 같은 모델 (테스트·레거시용, 경고 없음)."""
        return cls(None, lambda: llm, logger, purpose, warn_on_fallback=False)

    async def llm(self, request_id: str = "") -> Any:
        """현재 유효한 모델. 공급자가 None 이면 폴백(처음 1회 생성)."""
        resolved = await self._from_provider(request_id)
        if resolved is not None:
            return resolved
        return self._use_fallback(request_id)

    async def structured(self, schema: type, request_id: str = "") -> Any:
        """``llm().with_structured_output(schema)`` — 같은 모델·스키마면 체인 재사용.

        Plan SC-3: 관리자가 모델을 바꾸면 공급자가 새 인스턴스를 돌려주므로
        다음 호출에서 체인을 다시 만든다.
        """
        llm = await self.llm(request_id)
        cached = self._chains.get(schema)
        if cached is not None and cached[0] is llm:
            return cached[1]
        # Act-1 G-2: 지역 변수 체인을 반환해 다른 호출이 캐시를 바꿔도 섞이지 않게 한다
        chain = llm.with_structured_output(schema)
        self._chains[schema] = (llm, chain)
        return chain

    async def _from_provider(self, request_id: str) -> Any | None:
        if self._provider is None:
            return None
        try:
            return await self._provider.get(self._temperature)
        except Exception as e:
            # 포트 계약상 예외를 던지지 않지만(DR-7), 방어적으로 폴백한다.
            self._logger.warning(
                "Utility LLM provider raised — using fallback model",
                purpose=self._purpose,
                request_id=request_id,
                error=str(e),
            )
            return None

    def _use_fallback(self, request_id: str) -> Any:
        if self._fallback_factory is None:
            error = RuntimeError(
                f"보조 LLM 을 해석하지 못했고 폴백 모델도 없습니다: {self._purpose}"
            )
            self._logger.error(
                "Utility LLM unavailable and no fallback",
                exception=error,
                purpose=self._purpose,
                request_id=request_id,
            )
            raise error
        if self._warn_on_fallback:
            self._logger.warning(
                "Utility LLM unavailable — using fallback model",
                purpose=self._purpose,
                request_id=request_id,
            )
        if self._fallback is None:
            self._fallback = self._fallback_factory()
        return self._fallback
