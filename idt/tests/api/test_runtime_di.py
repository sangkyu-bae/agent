"""runtime_di 슬롯 — lifespan 이 넣은 값이 요청 시점에 보인다 (main-di-split §3.2, T-2).

옮기기 전 main.py 전역의 동작(값, 미초기화 시 예외 문구)을 그대로 지키는지 본다.
"""
import pytest
from src.api import runtime_di


@pytest.fixture(autouse=True)
def _restore_slots(monkeypatch):
    for slot in (
        "_attachment_store",
        "_hybrid_search_use_case",
        "_routed_retrieval_use_case",
        "_supervisor_excel_workflow",
    ):
        monkeypatch.setattr(runtime_di, slot, None)


@pytest.mark.parametrize(
    ("setter", "getter"),
    [
        ("set_attachment_store", "get_attachment_store"),
        ("set_hybrid_search_use_case", "get_configured_hybrid_search_use_case"),
        ("set_routed_retrieval_use_case", "get_configured_routed_retrieval_use_case"),
        ("set_supervisor_excel_workflow", "get_configured_excel_analysis_workflow"),
    ],
)
def test_setter_value_is_visible_through_getter(setter, getter):
    # lifespan 보다 먼저 getter 를 가져온 소비자도 나중에 넣은 값을 봐야 한다.
    captured_getter = getattr(runtime_di, getter)
    value = object()
    getattr(runtime_di, setter)(value)
    assert captured_getter() is value


@pytest.mark.parametrize(
    ("getter", "message"),
    [
        (
            "get_configured_hybrid_search_use_case",
            "HybridSearchUseCase not initialized",
        ),
        (
            "get_configured_routed_retrieval_use_case",
            "RoutedRetrievalUseCase not initialized",
        ),
    ],
)
def test_unset_search_slot_raises_same_error(getter, message):
    with pytest.raises(RuntimeError, match=message):
        getattr(runtime_di, getter)()


@pytest.mark.parametrize(
    "getter", ["get_attachment_store", "get_configured_excel_analysis_workflow"]
)
def test_unset_optional_slot_returns_none(getter):
    assert getattr(runtime_di, getter)() is None


def test_clearing_slot_restores_uninitialized_state():
    runtime_di.set_hybrid_search_use_case(object())
    runtime_di.set_hybrid_search_use_case(None)
    with pytest.raises(RuntimeError):
        runtime_di.get_configured_hybrid_search_use_case()
