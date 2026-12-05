"""EvidenceBudgetPolicy 단위 테스트.

Design Ref: document-generator-evidence-budget §3.2 (R1~R6), §8.2 (T-1~T-15).
"""

import json

import pytest
from src.domain.agent_builder.evidence_budget_policy import (
    EvidenceBudgetPolicy,
    EvidenceItem,
)

SEP = "\n\n---\n\n"


def _legacy(items: list[EvidenceItem]) -> str:
    """기존 _split_fill_context 와 같은 형식."""
    return SEP.join(f"[{i.name}]\n{i.body}" for i in items)


def _big_json(n_rows: int, tag: str) -> str:
    rows = [{"date": f"2026-01-{i:04d}", "value": f"{tag}{i}"} for i in range(n_rows)]
    return json.dumps({"items": rows}, ensure_ascii=False, indent=2)


def _section(text: str, name: str) -> str:
    """렌더 결과에서 name 워커 블록(머리말 제외 본문)을 꺼낸다."""
    for block in text.split(SEP):
        head, _, body = block.partition("\n")
        if head == f"[{name}]":
            return body
    raise AssertionError(f"{name} not found")


class TestUnderBudget:
    def test_t1_plain_text_is_byte_identical(self):
        items = [
            EvidenceItem("search_worker", "연체율 1.5%"),
            EvidenceItem("w2", "본문 둘"),
        ]
        result = EvidenceBudgetPolicy(max_chars=1000).render(items)
        assert result.text == _legacy(items)
        assert result.truncated is False

    def test_t2_indented_json_is_compacted_with_same_value(self):
        body = json.dumps(
            {"price": "190900", "이름": "삼성전자"}, ensure_ascii=False, indent=2
        )
        result = EvidenceBudgetPolicy(max_chars=1000).render([EvidenceItem("w", body)])
        kept = _section(result.text, "w")
        assert kept == '{"price":"190900","이름":"삼성전자"}'
        assert json.loads(kept) == json.loads(body)

    def test_t3_broken_json_kept_as_is(self):
        body = '{"a": 1,\n  "b": '
        result = EvidenceBudgetPolicy(max_chars=1000).render([EvidenceItem("w", body)])
        assert _section(result.text, "w") == body

    def test_t10_empty_items_and_empty_body(self):
        policy = EvidenceBudgetPolicy(max_chars=100)
        assert policy.render([]).text == ""
        assert policy.render([]).stats == ()
        assert policy.render([EvidenceItem("w", "")]).text == "[w]\n"


class TestAllocation:
    def test_t4_small_items_kept_whole_large_item_cut(self):
        items = [
            EvidenceItem("small_a", "a" * 100),
            EvidenceItem("big", "b" * 5000),
            EvidenceItem("small_b", "c" * 100),
        ]
        result = EvidenceBudgetPolicy(max_chars=1000).render(items)
        assert len(result.text) <= 1000
        assert _section(result.text, "small_a") == "a" * 100
        assert _section(result.text, "small_b") == "c" * 100
        assert "생략" in _section(result.text, "big")
        assert result.truncated is True

    def test_t5_large_items_get_equal_shares(self):
        items = [EvidenceItem(f"w{i}", str(i) * 4000) for i in range(3)]
        result = EvidenceBudgetPolicy(max_chars=3000).render(items)
        assert len(result.text) <= 3000
        lens = [
            len(f"[w{i}]\n") + len(_section(result.text, f"w{i}")) for i in range(3)
        ]
        assert max(lens) - min(lens) <= 1

    def test_t6_single_huge_item_uses_whole_budget(self):
        result = EvidenceBudgetPolicy(max_chars=1000).render(
            [EvidenceItem("w", "x" * 5000)]
        )
        assert len(result.text) == 1000
        kept = _section(result.text, "w")
        assert kept.startswith("x") and kept.endswith("x")  # 앞·뒤 보존 (Act-1 G-5)
        assert "…(중간 " in kept

    def test_t9_render_order_follows_input_order(self):
        items = [
            EvidenceItem("first_big", "b" * 3000),
            EvidenceItem("second_small", "s" * 10),
            EvidenceItem("third_big", "c" * 3000),
        ]
        text = EvidenceBudgetPolicy(max_chars=1500).render(items).text
        heads = [blk.partition("\n")[0] for blk in text.split(SEP)]
        assert heads == ["[first_big]", "[second_small]", "[third_big]"]

    def test_reproduction_shape_keeps_every_worker(self):
        """삼성전자 재현과 같은 모양: 뒤쪽 워커가 사라지지 않는다."""
        items = [
            EvidenceItem("find_corp", json.dumps({"symbol": "005930"}, indent=2)),
            EvidenceItem("list_disclosures", _big_json(300, "D")),
            EvidenceItem("get_financials", _big_json(60, "F")),
            EvidenceItem("get_quote", json.dumps({"price": "190900"}, indent=2)),
            EvidenceItem("get_price_history", _big_json(150, "P")),
        ]
        result = EvidenceBudgetPolicy(max_chars=8000).render(items)
        assert len(result.text) <= 8000
        for item in items:
            assert f"[{item.name}]" in result.text
        assert "190900" in result.text
        # 오래된 순 시계열의 마지막(최신) 값이 남는다
        assert "P149" in _section(result.text, "get_price_history")


class TestCut:
    def test_t7_head_and_tail_preserved(self):
        body = "".join(chr(0xAC00 + i % 100) for i in range(5000))
        result = EvidenceBudgetPolicy(max_chars=1000, head_ratio=0.6).render(
            [EvidenceItem("w", body)]
        )
        kept = _section(result.text, "w")
        head, _, tail = kept.partition("\n…(중간 ")
        tail = tail.split(")…\n", 1)[1]
        assert body.startswith(head)
        assert body.endswith(tail)
        assert abs(len(head) - (len(head) + len(tail)) * 0.6) <= 1

    def test_t8_omission_count_is_exact(self):
        body = "z" * 5000
        result = EvidenceBudgetPolicy(max_chars=1000).render([EvidenceItem("w", body)])
        kept = _section(result.text, "w")
        n = int(kept.split("…(중간 ")[1].split("자 생략")[0].replace(",", ""))
        visible = kept.replace(f"\n…(중간 {n:,}자 생략)…\n", "")
        assert n == len(body) - len(visible)

    def test_t11_extreme_many_workers_small_budget(self):
        items = [EvidenceItem(f"worker_{i}", "y" * 500) for i in range(50)]
        result = EvidenceBudgetPolicy(max_chars=1000).render(items)
        for i in range(50):
            assert f"[worker_{i}]" in result.text
        # Act-1 G-2: 몫이 생략 표시보다 작으면 머리말만 남겨 상한을 지킨다
        assert len(result.text) <= 1000
        assert "생략" not in result.text
        assert all(s.truncated and s.kept_chars == 0 for s in result.stats)

    def test_empty_body_with_tiny_share_is_not_marked(self):
        """Act-1 G-3: 빈 본문은 몫이 작아도 잘린 것으로 치지 않는다."""
        items = [EvidenceItem("empty", "")] + [
            EvidenceItem(f"worker_{i}", "y" * 500) for i in range(80)
        ]
        result = EvidenceBudgetPolicy(max_chars=1000).render(items)
        assert _section(result.text, "empty") == ""
        assert result.stats[0].truncated is False


class TestMisc:
    @pytest.mark.parametrize(
        "kwargs", [{"max_chars": 0}, {"head_ratio": 1.0}, {"head_ratio": 0.0}]
    )
    def test_t12_invalid_args(self, kwargs):
        with pytest.raises(ValueError):
            EvidenceBudgetPolicy(**kwargs)

    def test_t13_numeric_literal_normalized(self):
        result = EvidenceBudgetPolicy(max_chars=1000).render(
            [EvidenceItem("w", '{\n  "rate": 1.50\n}')]
        )
        assert _section(result.text, "w") == '{"rate":1.5}'

    def test_json_array_is_compacted(self):  # Act-1 G-5 (Plan §4.2)
        body = json.dumps([{"a": 1}, {"b": "둘"}], ensure_ascii=False, indent=2)
        result = EvidenceBudgetPolicy(max_chars=1000).render([EvidenceItem("w", body)])
        assert _section(result.text, "w") == '[{"a":1},{"b":"둘"}]'

    def test_json_with_surrounding_whitespace_is_compacted(self):  # Act-1 G-5
        body = '\n\n  {\n  "k": "v"\n}  \n'
        result = EvidenceBudgetPolicy(max_chars=1000).render([EvidenceItem("w", body)])
        assert _section(result.text, "w") == '{"k":"v"}'

    def test_result_totals(self):  # Act-1 G-6
        body = json.dumps({"k": "v" * 3000}, indent=2)
        result = EvidenceBudgetPolicy(max_chars=500).render(
            [EvidenceItem("small", "abc"), EvidenceItem("w", body)]
        )
        assert result.original_chars == 3 + len(body)
        assert result.compacted_chars == sum(s.compacted_chars for s in result.stats)
        assert result.kept_body_chars == sum(s.kept_chars for s in result.stats)

    def test_t14_stats(self):
        body = json.dumps({"k": "v" * 3000}, indent=2)
        result = EvidenceBudgetPolicy(max_chars=500).render(
            [EvidenceItem("small", "abc"), EvidenceItem("w", body)]
        )
        small, big = result.stats
        assert (small.name, small.original_chars, small.compacted_chars) == (
            "small",
            3,
            3,
        )
        assert small.kept_chars == 3 and small.truncated is False
        assert big.original_chars == len(body)
        assert big.compacted_chars == len(
            json.dumps({"k": "v" * 3000}, separators=(",", ":"))
        )
        assert big.kept_chars == len(_section(result.text, "w"))
        assert big.truncated is True

    def test_t15_deterministic(self):
        items = [EvidenceItem("a", "a" * 3000), EvidenceItem("b", _big_json(80, "B"))]
        policy = EvidenceBudgetPolicy(max_chars=1200)
        assert policy.render(items) == policy.render(items)
