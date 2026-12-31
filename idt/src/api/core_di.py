"""공용 조립 (기반) — 로거, 확장 지점, MCP 암호화·신원 헤더.

Design Ref: main-di-split §2.3 — 조립 파일 중 가장 아래. 다른 `*_di.py` 와
`main.py` 를 import 하지 않는다.
"""
import logging
from typing import Optional

from src.config import settings
from src.domain.extension_hooks import ExtensionHooks
from src.infrastructure.logging import StructuredLogger
from src.infrastructure.mcp_registry.identity_headers import (
    IdentityHeaderProviderFactory,
    SessionScopedUserReader,
)
from src.infrastructure.mcp_registry.identity_token import HmacIdentityTokenSigner
from src.infrastructure.persistence.database import get_session_factory
from src.infrastructure.security.secret_cipher import SecretCipher

# Global logger instance
_app_logger: Optional[StructuredLogger] = None


def get_app_logger() -> StructuredLogger:
    """Get the application logger instance.

    Returns:
        StructuredLogger instance.
    """
    global _app_logger
    if _app_logger is None:
        log_level = logging.DEBUG if settings.debug else logging.INFO
        _app_logger = StructuredLogger(name="idt_api", level=log_level)
    return _app_logger


# graph-rag-foundation §3.1 / D11: 코어 확장 지점 단일 레지스트리. 확장 모듈은 기동 시
# 한 번 등록하고, 아무것도 등록하지 않으면 모든 슬롯이 None(기존 동작과 동일).
_extension_hooks: ExtensionHooks = ExtensionHooks()


def get_extension_hooks() -> ExtensionHooks:
    return _extension_hooks


def mcp_cipher() -> SecretCipher | None:
    """settings.mcp_secret_key가 설정돼 있으면 SecretCipher를, 없으면 None을 반환한다.

    빈 키면 암호화 비활성(SSE 등 시크릿 없는 서버는 그대로 동작).
    """
    key = settings.mcp_secret_key
    return SecretCipher(key) if key else None


def make_identity_headers(
    logger, *, user_cache_ttl: float | None = None
) -> IdentityHeaderProviderFactory:
    """mcp-identity-header §2.1 — 도구를 실제로 '실행'하는 경로에만 주입한다.

    일반 채팅(MCPToolCache)은 도구를 전 사용자 공용 키로 캐시하므로 주입하지
    않는다 — 사용자별 공급자가 캐시되면 신원이 섞인다. 그 경로의 신원 서버
    도구는 배선 오류로 실패하고 헤더 없이 나가지 않는다.
    """
    user_reader = SessionScopedUserReader(
        session_factory=get_session_factory(), logger=logger
    )
    if user_cache_ttl is not None:
        # 시장 분석만 — 호출마다 실행자를 다시 읽지 않는다 (lookup_cache 참고)
        from src.infrastructure.cache.ttl_lookup_cache import (
            CachedUserReader,
        )

        user_reader = CachedUserReader(user_reader, ttl_seconds=user_cache_ttl)
    return IdentityHeaderProviderFactory(
        user_reader=user_reader,
        signer=HmacIdentityTokenSigner(),
        logger=logger,
    )
