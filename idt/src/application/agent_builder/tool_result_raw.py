"""도구 결과 원문 보관 키 (agent-stream-noise-fix Design §3.3).

큰 표를 요약한 ToolMessage는 LLM용 요약을 content에, 원문을 additional_kwargs에
둔다. `artifact`는 MCP 어댑터(content_and_artifact)가 이미 쓰므로 건드리지 않는다.
additional_kwargs는 OpenAI·Anthropic 메시지 변환에서 내보내지 않아 LLM 입력 토큰에
원문이 다시 들어가지 않는다(테스트로 고정).

원천 추출처럼 "도구가 실제로 돌려준 값"이 필요한 곳은 raw_tool_text()를 쓴다.
미들웨어 모듈과 분리해 추출 모듈이 미들웨어를 import하지 않게 한다.
"""
from __future__ import annotations

from typing import Any

from src.application.agent_builder.message_content import message_text

TOOL_RAW_TEXT_KEY = "tool_raw_text"


def raw_tool_text(msg: Any) -> str:
    """보관 원문이 있으면 그것, 없으면 본문 텍스트(옛 메시지·요약 안 된 결과)."""
    kept = (getattr(msg, "additional_kwargs", None) or {}).get(TOOL_RAW_TEXT_KEY)
    if isinstance(kept, str):
        return kept
    return message_text(msg)
