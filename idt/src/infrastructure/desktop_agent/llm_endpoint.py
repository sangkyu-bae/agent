"""만들어진 LLM 클라이언트가 실제로 접속할 호스트. Design Ref: windows-desktop-agent §7.1.

DB 의 base_url 은 쓰지 않는다. LLMFactory 가 anthropic 의 base_url 을 무시하고, 환경변수가
주소를 바꿀 수 있어 DB 값과 실제 접속 주소가 다를 수 있다(F3, F4).
"""

from __future__ import annotations

import httpx
from langchain_anthropic import ChatAnthropic
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI


def actual_host(llm: object) -> str | None:
    """SDK 내부 속성을 읽는다. 버전이 바뀌어 읽지 못하면 None(외부 취급)이다."""
    try:
        if isinstance(llm, ChatOpenAI):
            return httpx.URL(str(llm.root_async_client.base_url)).host
        if isinstance(llm, ChatAnthropic):
            return httpx.URL(str(llm._async_client.base_url)).host
        if isinstance(llm, ChatOllama):
            return httpx.URL(str(llm._async_client._client.base_url)).host
    except AttributeError:
        return None
    return None
