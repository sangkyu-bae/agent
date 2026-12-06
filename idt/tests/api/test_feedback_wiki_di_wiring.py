"""main.py get_feedback_wiki_service() 저장소 배선.

feedback-wiki-draft-repo-fix Design §8.1 T-4·T-5.

서비스 기본 빌더가 WikiArticleRepository 를 인자 2개로 만들어 TypeError 가 났고,
예외가 warning 으로 삼켜져 👎→위키 초안이 항상 0건이었다. 단위 테스트는 가짜
repo_builder 를 넘겨 이 경로를 가렸다 — 그래서 실제 DI 함수가 만든 빌더를 검사한다.
"""
from unittest.mock import MagicMock

import pytest
from src.infrastructure.wiki.wiki_repository import WikiArticleRepository


@pytest.fixture
def main_module(monkeypatch):
    import src.api.main as main

    monkeypatch.setattr(main, "_feedback_wiki_singleton", None)
    return main


@pytest.fixture
def fake_stack(main_module, monkeypatch):
    embedding, vector_store = MagicMock(), MagicMock()
    stack = (embedding, vector_store, "wiki_test_collection")
    calls = {"n": 0}

    def _fake_get_wiki_vector_stack():
        calls["n"] += 1
        return stack

    monkeypatch.setattr(
        main_module, "get_wiki_vector_stack", _fake_get_wiki_vector_stack
    )
    return stack, calls


# T-4 (Plan SC-1, FR-01)
def test_repo_builder_creates_real_wiki_repository(main_module, fake_stack):
    (embedding, vector_store, collection), _ = fake_stack
    service = main_module.get_feedback_wiki_service()

    repo = service._repo_builder(MagicMock())

    assert isinstance(repo, WikiArticleRepository)
    assert repo._embedding is embedding
    assert repo._vector_store is vector_store
    assert repo._collection == collection


# T-5 (Plan 위험 2): 빌더를 부르기 전에는 무거운 위키 클라이언트를 만들지 않는다
def test_vector_stack_is_lazy_until_builder_called(main_module, fake_stack):
    _, calls = fake_stack
    service = main_module.get_feedback_wiki_service()
    assert calls["n"] == 0

    service._repo_builder(MagicMock())
    assert calls["n"] == 1
