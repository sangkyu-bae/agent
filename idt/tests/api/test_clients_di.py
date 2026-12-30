"""main-di-split M1 — 앱 수명 공유 클라이언트 (Design §3.3, §8.2 T-1 / Plan SC-1).

문서 청크 조회·삭제 팩토리가 요청마다 Qdrant/ES 클라이언트를 만들면 요청당
약 1초의 생성 비용이 들고 닫히지 않은 클라이언트가 쌓인다. 반복 호출해도
생성은 프로세스 수명 동안 1회임을 고정한다.
"""
import ast
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.api import clients_di
from src.api.routes.doc_browse_router import (
    get_chunks_use_case,
    get_delete_document_use_case,
)


@pytest.fixture
def fresh_cache():
    """캐시를 비우고 시작하고, 페이크가 다른 테스트로 새지 않게 다시 비운다."""
    getters = (clients_di.get_qdrant_client, clients_di.get_es_client)
    for getter in getters:
        getter.cache_clear()
    yield
    for getter in getters:
        getter.cache_clear()


class TestSharedClients:

    def test_qdrant_client_is_constructed_once(self, fresh_cache, monkeypatch):
        ctor = MagicMock(name="AsyncQdrantClient")
        monkeypatch.setattr(clients_di, "AsyncQdrantClient", ctor)

        clients = {id(clients_di.get_qdrant_client()) for _ in range(3)}

        assert len(clients) == 1
        ctor.assert_called_once_with(
            host=clients_di.settings.qdrant_host,
            port=clients_di.settings.qdrant_port,
        )

    def test_es_client_is_constructed_once(self, fresh_cache, monkeypatch):
        es_cls = MagicMock(name="ElasticsearchClient")
        monkeypatch.setattr(clients_di, "ElasticsearchClient", es_cls)

        clients = {id(clients_di.get_es_client()) for _ in range(3)}

        assert len(clients) == 1
        es_cls.from_config.assert_called_once()
        config = es_cls.from_config.call_args.args[0]
        assert (config.ES_HOST, config.ES_PORT, config.ES_SCHEME) == (
            clients_di.settings.es_host,
            clients_di.settings.es_port,
            clients_di.settings.es_scheme,
        )

    def test_module_does_not_import_main(self):
        """공용 모듈이 main 을 import 하면 순환 참조가 된다 (Design §2.1)."""
        tree = ast.parse(Path(clients_di.__file__).read_text(encoding="utf-8"))
        imported = {
            node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
        }
        assert "src.api.main" not in imported


class TestDocBrowseWiring:

    @pytest.fixture
    def main_ctors(self, monkeypatch):
        """조립이 끝난 뒤 main 이 클라이언트를 새로 만들면 계수된다."""
        import src.api.main as main_mod

        qdrant_ctor = MagicMock(name="AsyncQdrantClient")
        es_cls = MagicMock(name="ElasticsearchClient")
        monkeypatch.setattr(main_mod, "AsyncQdrantClient", qdrant_ctor)
        monkeypatch.setattr(main_mod, "ElasticsearchClient", es_cls)
        return main_mod.app, qdrant_ctor, es_cls

    def test_chunks_requests_reuse_client(self, main_ctors):
        app, qdrant_ctor, _ = main_ctors
        factory = app.dependency_overrides[get_chunks_use_case]

        clients = {id(factory()._client) for _ in range(3)}

        assert len(clients) == 1
        assert qdrant_ctor.call_count == 0

    def test_delete_requests_reuse_clients(self, main_ctors):
        app, qdrant_ctor, es_cls = main_ctors
        factory = app.dependency_overrides[get_delete_document_use_case]

        use_cases = [factory(session=MagicMock()) for _ in range(3)]

        assert len({id(uc._qdrant_client) for uc in use_cases}) == 1
        assert qdrant_ctor.call_count == 0
        assert es_cls.from_config.call_count == 0

    def test_delete_keeps_session_per_request(self, main_ctors):
        """클라이언트만 공유한다 — DB 세션은 요청마다 달라야 한다 (FR-01)."""
        app, _, _ = main_ctors
        factory = app.dependency_overrides[get_delete_document_use_case]

        first, second = factory(session=MagicMock()), factory(session=MagicMock())

        assert first._metadata_repo is not second._metadata_repo
