"""공용 조립 (LLM) — 팩토리, 보조 LLM 공급자, 근거 판정 공급자.

Design Ref: main-di-split §2.3. 새 소비자는 `pii_llm_factory` 를 쓴다.
`raw_llm_factory` 는 마스킹이 없으므로 쓰려면
tests/application/pii_masking/test_boundary_contract.py 에 사유를 적는다.
"""
from datetime import datetime
from typing import Optional

from src.api.core_di import get_app_logger
from src.api.pii_di import pii_guard_masker
from src.application.llm_model.utility_llm_provider import UtilityLLMProvider
from src.application.pii_masking.guarded_llm_factory import PiiGuardedLLMFactory
from src.config import settings
from src.domain.llm.interfaces import UtilityLLMProviderPort
from src.domain.llm_model.entity import LlmModel
from src.infrastructure.cache.in_memory_cache import InMemoryCache
from src.infrastructure.llm.llm_factory import LLMFactory
from src.infrastructure.llm_model.llm_model_repository import LlmModelRepository
from src.infrastructure.persistence.database import get_session_factory

# 마스킹이 없는 원본 팩토리 (앱 수명)
raw_llm_factory: LLMFactory = LLMFactory(
    anthropic_default_max_output_tokens=settings.anthropic_default_max_output_tokens
)


# pii-masking-integration §11.1: 앱 싱글턴 보조 LLM 소비자용.
# 만드는 모델을 GuardedLlm 으로 감싼다. masker 는 호출 시점에 조회한다.
# WorkflowCompiler 에는 넘기지 않는다 — 컴파일러는 raw 모델이 필요하고
# 스스로 런 scope 로 감싼다.
pii_llm_factory = PiiGuardedLLMFactory(raw_llm_factory, lambda: pii_guard_masker())


# admin-default-llm-routing: 보조 LLM 공급자 (앱 수명 싱글톤, lazy).
# 관리자가 지정한 기본/보조 모델을 요청 시점마다 해석해 어댑터에 공급한다.
# _default_llm_model 과 달리 부팅 시 고정되지 않는다 — 재시작 없는 교체가 목적.
_utility_llm_provider: Optional[UtilityLLMProvider] = None


def get_utility_llm_provider() -> UtilityLLMProvider:
    """보조 LLM 공급자 lazy 싱글톤 (admin-default-llm-routing §2.1).

    세션은 보유하지 않는다 — 캐시 미스 시에만 session_factory 로 단기 읽기
    세션을 연다 (Design §9.4).
    """
    global _utility_llm_provider
    if _utility_llm_provider is None:
        app_logger = get_app_logger()
        cache = InMemoryCache(
            default_ttl_seconds=settings.llm_model_cache_ttl_seconds,
            max_entries=64,
        )
        _utility_llm_provider = UtilityLLMProvider(
            cache=cache,
            # pii-masking-integration §11.1: 보조 LLM 전부가 이 공급자를 거친다.
            llm_factory=pii_llm_factory,
            session_factory=get_session_factory(),
            repo_builder=lambda session: LlmModelRepository(
                session=session, logger=app_logger
            ),
            logger=app_logger,
            utility_model_name=settings.utility_llm_model_name,
            ttl_seconds=settings.llm_model_cache_ttl_seconds,
            max_instances=settings.llm_instance_cache_max_entries,
        )
        # llm-routing-hardcoded-openai FR-06: .env 값이 관리자 기본 모델보다
        # 우선한다는 사실을 부팅 로그로 드러낸다(규칙은 그대로 유지).
        app_logger.info(
            "Utility LLM source",
            request_id="utility-llm-provider",
            # Act-1 G-3: 설정 출처일 뿐 — env 모델이 비활성·미등록이면 공급자가
            # 관리자 기본 모델로 내려가며 별도 warning 을 남긴다.
            configured_source=(
                "env" if settings.utility_llm_model_name else "admin_default"
            ),
            configured_model_name=settings.utility_llm_model_name,
        )
    return _utility_llm_provider


# draft-grounding-check: 근거 판정 전용 공급자 (앱 수명 싱글톤, lazy).
_grounding_judge_llm_provider: Optional[UtilityLLMProvider] = None


# answer-citation-verification D-15·D-16: 관리자 설정 모델 → 위 env 공급자 순으로 해석.
_admin_grounding_judge_llm_provider: UtilityLLMProviderPort | None = None


def get_grounding_judge_llm_provider() -> UtilityLLMProviderPort:
    """근거 판정기 LLM 공급자 — 관리자 설정 모델 우선, 없으면 env 공급자.

    관리자 화면(grounding_judge_setting)에서 고른 활성 채팅 모델을 먼저 쓰고,
    비었거나 쓸 수 없으면 기존 env 공급자(_env_grounding_judge_llm_provider)로 내려간다.
    """
    global _admin_grounding_judge_llm_provider
    if _admin_grounding_judge_llm_provider is None:
        from src.api.grounding_judge_di import build_grounding_judge_provider

        _admin_grounding_judge_llm_provider = build_grounding_judge_provider(
            fallback=_env_grounding_judge_llm_provider(),
            # pii-masking-integration §8.6: 판정 경로는 마스킹 팩토리를 쓴다.
            llm_factory=pii_llm_factory,
            session_factory=get_session_factory(),
            logger=get_app_logger(),
            ttl_seconds=settings.llm_model_cache_ttl_seconds,
        )
    return _admin_grounding_judge_llm_provider


def _env_grounding_judge_llm_provider() -> UtilityLLMProvider:
    """env 판정 공급자 — settings.grounding_judge_model 을 이름으로 해석.

    유틸리티 공급자와 같은 해석 규칙(활성 모델 이름 일치 → 실패 시 기본 모델)을
    쓰되 모델만 분리한다. 빈 값이면 유틸리티 공급자를 그대로 쓴다.
    관리자 모델 수정은 TTL(llm_model_cache_ttl_seconds) 후 반영된다.
    """
    global _grounding_judge_llm_provider
    if not settings.grounding_judge_model:
        return get_utility_llm_provider()
    if _grounding_judge_llm_provider is None:
        app_logger = get_app_logger()
        _grounding_judge_llm_provider = UtilityLLMProvider(
            cache=InMemoryCache(
                default_ttl_seconds=settings.llm_model_cache_ttl_seconds,
                max_entries=8,
            ),
            # pii-masking-integration §8.6: module-3 실런에서 원문 누출이 확인된 경로.
            llm_factory=pii_llm_factory,
            session_factory=get_session_factory(),
            repo_builder=lambda session: LlmModelRepository(
                session=session, logger=app_logger
            ),
            logger=app_logger,
            utility_model_name=settings.grounding_judge_model,
            ttl_seconds=settings.llm_model_cache_ttl_seconds,
            max_instances=4,
        )
    return _grounding_judge_llm_provider


# search-node-query-pipeline: provider별 API 키 환경변수 매핑.
# LLMFactory는 provider/model_name/api_key_env만 사용한다 (llm_factory.py).
SEARCH_PIPELINE_API_KEY_ENV = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "ollama": "",  # ollama는 API 키 불필요
}


def build_search_pipeline_llm_model() -> LlmModel | None:
    """settings → search 파이프라인용 경량 LlmModel (DB 미등록 인라인 엔티티).

    provider/model 미설정 시 None → WorkflowCompiler가 per-run LLM 사용 (D3).
    API 키 부재 등 생성 실패는 compile 시점 fallback이 흡수한다.
    """
    provider = settings.search_pipeline_provider
    model_name = settings.search_pipeline_model_name
    if not provider or not model_name:
        return None
    now = datetime.now()
    return LlmModel(
        id="search-pipeline-llm",
        provider=provider,
        model_name=model_name,
        display_name=f"Search Pipeline ({model_name})",
        description=None,
        api_key_env=SEARCH_PIPELINE_API_KEY_ENV.get(provider, "OPENAI_API_KEY"),
        max_tokens=None,
        is_active=True,
        is_default=False,
        created_at=now,
        updated_at=now,
    )
