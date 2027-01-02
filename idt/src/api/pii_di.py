"""공용 조립 (PII 마스킹) — LLM 조립보다 아래에 둔다.

Design Ref: main-di-split §2.2 — LLM 팩토리가 마스커를 필요로 하고 프롬프트 가드는
LLM 공급자를 필요로 한다. 둘을 한 파일에 두면 LLM 조립과 순환 참조가 생긴다.
"""
from typing import TYPE_CHECKING, Optional

from src.api.core_di import get_app_logger
from src.config import settings

if TYPE_CHECKING:
    from src.application.pii_masking.message_masker import PiiMessageMasker
    from src.domain.pii_masking.interfaces import PiiInspectPort


# pii-masking-integration Design §2.1, §6.2: 외부 LLM 경계 PII 마스킹 (앱 수명 싱글톤).
# 소비 지점: WorkflowCompiler(pii_masker=), RunAgentUseCase(pii_masker=), lifespan.
# prompt guard 와 달리 on 모드 조립 실패는 올린다 — 보호를 켰다고 믿는 상태에서
# 경계가 조용히 빠지는 쪽이 더 위험하다(D-02, prompt guard G-10 교훈).
_pii_masker: Optional["PiiMessageMasker"] = None
_pii_masker_built = False


def get_pii_masker() -> Optional["PiiMessageMasker"]:
    """None 이면 해제 (D-03). on 모드 조립 실패는 예외, shadow 는 경고 후 None."""
    global _pii_masker, _pii_masker_built
    if _pii_masker_built:
        return _pii_masker
    if not settings.pii_masking_enabled:
        _pii_masker_built = True
        return None
    try:
        _pii_masker = _build_pii_masker()
    except Exception as e:  # noqa: BLE001 — 모드별 처리가 목적
        if settings.pii_masking_mode == "on":
            raise
        get_app_logger().warning(
            "pii_masking assembly failed in shadow mode — masking disabled",
            exception=e,
        )
    _pii_masker_built = True
    return _pii_masker


def _build_pii_masker() -> "PiiMessageMasker":
    from src.application.pii_masking.message_masker import PiiMessageMasker
    from src.application.pii_masking.pii_masking_service import PiiMaskingService
    from src.application.pii_masking.schemas import PiiMaskingConfig
    from src.infrastructure.pii_masking.regex_detectors import RegexPiiDetector

    config = PiiMaskingConfig.from_settings(
        mode=settings.pii_masking_mode, types_csv=settings.pii_masking_types,
    )
    service = PiiMaskingService(
        detector=RegexPiiDetector(), logger=get_app_logger(), config=config,
    )
    return PiiMessageMasker(service)


def get_pii_inspector() -> Optional["PiiInspectPort"]:
    """FR-10 — MCP 경계 검사기. 마스킹 해제면 None(검사·고아 차단 모두 꺼짐)."""
    masker = get_pii_masker()
    return masker.inspector if masker is not None else None


def pii_guard_masker() -> Optional["PiiMessageMasker"]:
    """PiiGuardedLLMFactory 용 지연 조회 — 호출 시점의 masker 를 쓴다."""
    return get_pii_masker()


def pii_tracing_conflict() -> bool:
    """D-06 — LangSmith 체인 추적은 상태 원본을 기록해 모델 경계로 막을 수 없다."""
    return (
        bool(settings.langsmith_tracing)
        and settings.pii_masking_enabled
        and settings.pii_masking_mode == "on"
    )
