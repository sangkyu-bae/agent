"""builder-save-robustness §1.3 — 에이전트 변경 API 는 응답 전에 커밋한다.

기본 scope("request")는 yield 의존성 종료(=커밋)를 응답 전송 뒤에 실행한다.
실서버에서 200 직후 이어진 PATCH 가 중복 키 500, 생성 직후 GET 이 404 를 받았다
(E-2 재현). TestClient 는 커밋까지 기다려 재현되지 않으므로 배선을 계약으로 고정한다.
"""
import inspect

from src.api.main import create_agent_builder_factories


def _session_scope(factory) -> str | None:
    dep = inspect.signature(factory).parameters["session"].default
    return getattr(dep, "scope", None)


def test_mutating_agent_factories_commit_before_response():
    create_f, update_f, _run, _get, _list, delete_f, *_ = (
        create_agent_builder_factories()
    )
    for factory in (create_f, update_f, delete_f):
        assert _session_scope(factory) == "function", factory.__name__


def test_read_factories_keep_request_scope():
    """조회는 응답 뒤 커밋이어도 무해 — 범위를 넓히지 않는다(Design §2.0)."""
    _c, _u, _run, get_f, list_f, *_ = create_agent_builder_factories()
    for factory in (get_f, list_f):
        assert _session_scope(factory) != "function", factory.__name__
