"""웹 근거의 채택 구분 — web-search-freshness Design §4.3 (T12·T13)."""

from datetime import timedelta

from src.domain.agent_run.source_policy import RunEvidence, RunSourcePolicy
from src.interfaces.schemas.agent_run_response import SourceItemDto

from tests.domain.agent_run.test_source_policy import T0, _retrieval, _web


def _marked(id_: str, url: str, used, **kwargs):
    row = _web(id_, url, **kwargs)
    if used is not None:
        row.metadata_json["used"] = used
    return row


def _build(*rows, max_items=10):
    evidence = RunEvidence(
        retrievals=list(rows), tool_calls=[], filenames={}, mcp_tools={},
    )
    return RunSourcePolicy.build(evidence, max_items=max_items)


def test_adopted_first_then_unknown_then_unused():
    items = _build(
        _marked("1", "https://e/1", False, rank=1),
        _marked("2", "https://e/2", None, rank=2),
        _marked("3", "https://e/3", True, rank=3),
        _marked("4", "https://e/4", True, rank=4),
    )
    assert [i.key[-1] for i in items] == ["3", "4", "2", "1"]


def test_same_url_is_represented_by_adopted_row():
    items = _build(
        _marked("1", "https://e/1", False),
        _marked("2", "https://e/1", True, created_at=T0 + timedelta(seconds=9)),
    )
    assert [i.used for i in items] == [True]


def test_unused_web_sources_do_not_take_chip_slots():
    """G10: 접힌 줄의 건수가 상한에 잘리지 않고, 쓴 자료의 자리도 빼앗지 않는다."""
    unused = [_marked(f"n{i}", f"https://e/n{i}", False, rank=i) for i in range(8)]
    used = [_marked(f"y{i}", f"https://e/y{i}", True, rank=i) for i in range(3)]
    items = _build(*unused, *used, max_items=2)
    assert [i.used for i in items] == [True] * 2 + [False] * 8


def test_payload_and_dto():
    """실시간 payload 와 재진입 DTO 가 같은 값을 싣고, 정보가 없으면 키가 없다."""
    used, unknown, unused = _build(
        _marked("1", "https://e/1", True), _marked("2", "https://e/2", None),
        _marked("3", "https://e/3", False),
    )
    assert used.to_payload()["used"] is True
    assert unused.to_payload()["used"] is False
    assert "used" not in unknown.to_payload()
    dtos = [SourceItemDto(**i.to_payload()).used for i in (used, unknown, unused)]
    assert dtos == [True, None, False]


def test_non_boolean_and_document_rows_have_no_flag():
    doc = _retrieval("d", metadata={"used": True})
    items = _build(doc, _marked("1", "https://e/1", "yes"))
    assert [i.used for i in items] == [None, None]
