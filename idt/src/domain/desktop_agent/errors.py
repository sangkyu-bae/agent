"""PC 작업 모듈의 오류. 메시지에 요청문·입력값을 넣지 않는다.

Design Ref: windows-desktop-agent §6.1
"""


class DesktopAgentError(Exception):
    code = "DESKTOP_AGENT_ERROR"
    http_status = 500
    message = "PC 작업을 처리하지 못했습니다"

    def __init__(self, message: str | None = None, details: dict | None = None) -> None:
        super().__init__(message or self.message)
        self.details = details or {}


class InvalidRequestError(DesktopAgentError):
    code, http_status = "INVALID_REQUEST", 422
    message = "요청 형식이 올바르지 않습니다"


class ExternalLlmBlockedError(DesktopAgentError):
    code, http_status = "EXTERNAL_LLM_BLOCKED", 403
    message = "이 장치에서는 외부 LLM을 사용할 수 없습니다"


class NotRunOwnerError(DesktopAgentError):
    code, http_status = "NOT_RUN_OWNER", 403
    message = "다른 사용자의 실행 기록입니다"


class ProcedureNotFoundError(DesktopAgentError):
    code, http_status = "PROCEDURE_NOT_FOUND", 404
    message = "사용할 수 있는 절차가 없습니다"


class RunNotFoundError(DesktopAgentError):
    code, http_status = "RUN_NOT_FOUND", 404
    message = "실행 기록이 없습니다"


class InvalidRunTransitionError(DesktopAgentError):
    code, http_status = "INVALID_RUN_TRANSITION", 409
    message = "실행 상태를 바꿀 수 없습니다"


class InvalidProcedureError(DesktopAgentError):
    code, http_status = "INVALID_PROCEDURE", 422
    message = "절차가 등록 규칙에 맞지 않습니다"


class LlmInterpretError(DesktopAgentError):
    """원인은 예외 종류 이름만 가진다. 원래 메시지에는 요청문이 섞일 수 있다(§6.2)."""

    code, http_status = "LLM_FAILED", 502
    message = "요청을 해석하지 못했습니다"

    def __init__(self, cause: str) -> None:
        super().__init__()
        self.cause = cause


class LlmNotConfiguredError(DesktopAgentError):
    code, http_status = "LLM_NOT_CONFIGURED", 503
    message = "PC 작업에 사용할 LLM이 설정되지 않았습니다"
