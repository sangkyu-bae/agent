"""document_theme 도메인 예외 (Design §6.1).

ValueError 계열은 라우터에서 422(입력 오류), 에이전트 저장 경로에서는 400으로 매핑된다.
"""


class InvalidThemeSpecError(ValueError):
    """spec 값의 범위·형식 위반. 메시지는 '<항목>: <사유>'."""


class InvalidThemeLogoError(ValueError):
    """로고 data URL 형식·MIME·크기 위반."""


class ThemeNotUsableError(ValueError):
    """문서 유형에 연결할 수 없는 테마(없음·삭제됨·열람 권한 없음)."""


class DocumentThemeNotFoundError(LookupError):
    """테마가 없거나 삭제됨, 또는 열람 권한이 없어 존재를 숨김 (404)."""
