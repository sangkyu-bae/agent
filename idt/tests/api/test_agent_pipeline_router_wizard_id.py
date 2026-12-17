"""/api/v1/agents/pipeline wizard_id 전달 — pipeline-trace-tree Design §8.2 T-14."""
import asyncio

import pytest

from src.api.routes.agent_pipeline_router import _sse_stream
from tests.api.test_agent_pipeline_router import StubPipeline, _created_items
from tests.api.test_agent_pipeline_router_kb_id import _client

_URL = "/api/v1/agents/pipeline"
_WIZARD_ID = "7a0f6d5e-1c1b-4a57-9d0e-2f3f0f6f1a11"


@pytest.mark.parametrize("url", [_URL, f"{_URL}/stream"])
def test_wizard_id_is_forwarded_as_string(url: str) -> None:
    stub = StubPipeline(_created_items())
    resp = _client(stub).post(
        url, json={"user_request": "문서 봇", "wizard_id": _WIZARD_ID}
    )
    assert resp.status_code == 200
    assert stub.calls[0]["wizard_id"] == _WIZARD_ID


def test_missing_wizard_id_is_none() -> None:
    stub = StubPipeline(_created_items())
    resp = _client(stub).post(_URL, json={"user_request": "문서 봇"})
    assert resp.status_code == 200
    assert stub.calls[0]["wizard_id"] is None


def test_non_uuid_wizard_id_is_422() -> None:
    stub = StubPipeline(_created_items())
    resp = _client(stub).post(
        _URL, json={"user_request": "문서 봇", "wizard_id": "홍길동 위저드"}
    )
    assert resp.status_code == 422
    assert stub.calls == []


def test_unknown_field_is_ignored() -> None:
    """프론트가 먼저 배포돼도 요청이 막히지 않는다 (Design §11.4)."""
    stub = StubPipeline(_created_items())
    resp = _client(stub).post(
        _URL, json={"user_request": "문서 봇", "field_from_future": "x"}
    )
    assert resp.status_code == 200


async def test_disconnect_closes_generator_without_gc() -> None:
    """Act-1 G-8 — 다음 이벤트가 이미 준비된 시점에 끊겨도 바로 닫는다."""
    closed = []

    class Tracked(StubPipeline):
        async def run(self, **kwargs):
            try:
                for item in self.items:
                    yield item
            finally:
                closed.append(True)

    stream = _sse_stream(Tracked(_created_items()), {})
    await anext(stream)
    await anext(stream)
    await asyncio.sleep(0.01)  # 다음 anext task 가 끝나 yield 에 멈춘 상태
    await stream.aclose()
    assert closed == [True]
