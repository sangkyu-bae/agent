"""앱 수명 공유 클라이언트 — 조립 파일(main.py · *_di.py)이 함께 쓴다.

Design Ref: main-di-split §3.3 — 클라이언트는 앱 수명, DB 세션은 요청 수명.
Qdrant 클라이언트는 생성할 때 서버 버전을 확인하느라 약 1초가 걸리므로
요청마다 만들지 않는다.

- 조립 단계(create_app)에서 호출해 클로저로 잡는다. 동기 의존성은 스레드 풀에서
  실행되므로 첫 요청에서 처음 부르면 동시에 두 번 생성될 수 있다.
- 여러 경로가 함께 쓰므로 사용하는 쪽에서 close() 하지 않는다.
- 이 모듈은 main.py 를 import 하지 않는다 (순환 참조 방지).
"""
from functools import lru_cache

from qdrant_client import AsyncQdrantClient

from src.config import settings
from src.infrastructure.config.elasticsearch_config import ElasticsearchConfig
from src.infrastructure.elasticsearch.es_client import ElasticsearchClient


@lru_cache(maxsize=1)
def get_qdrant_client() -> AsyncQdrantClient:
    """앱 전체가 공유하는 Qdrant 클라이언트."""
    return AsyncQdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)


@lru_cache(maxsize=1)
def get_es_client() -> ElasticsearchClient:
    """앱 전체가 공유하는 Elasticsearch 클라이언트."""
    return ElasticsearchClient.from_config(
        ElasticsearchConfig(
            ES_HOST=settings.es_host,
            ES_PORT=settings.es_port,
            ES_SCHEME=settings.es_scheme,
        )
    )
