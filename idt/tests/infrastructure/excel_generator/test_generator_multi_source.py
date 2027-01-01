"""ExcelGenerator 다중 원천 연결 테스트 (excel-multi-source-join Design §2.1·§3.7, module-4).

- 병합 원천(시트 키 "파일 / 시트")의 시트마다 카탈로그 항목이 생기고 union·join 이 실행된다
- 실행 메모는 "시트 '<이름>': " 접두로 결과 notes 에 담긴다
- 분석 단계에서 제외된 파일·첨부 직접 파싱 실패도 notes 로 알린다
- join 배수 상한은 생성자 인자로 조정된다
"""
import io
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest

from src.domain.excel_generator.exceptions import ExcelGenerateError
from src.infrastructure.agent_attachment.store import AgentAttachmentStore
from src.infrastructure.excel_export.pandas_excel_exporter import PandasExcelExporter
from src.infrastructure.excel_generator.generator import ExcelGenerator


class _FakeLLM:
    def __init__(self, *contents: str) -> None:
        self.contents = list(contents)
        self.calls: list = []

    async def ainvoke(self, messages, config=None):
        self.calls.append(messages)
        return SimpleNamespace(content=self.contents[min(len(self.calls), len(self.contents)) - 1])

    def prompt_text(self, n: int = 0) -> str:
        return "\n".join(m["content"] for m in self.calls[n])


def _generator(tmp_path, **kw):
    store = AgentAttachmentStore(str(tmp_path / "attachments"))
    gen = ExcelGenerator(
        exporter=PandasExcelExporter(), attachment_store=store,
        logger=MagicMock(), **kw,
    )
    return gen, store


def _sheet(columns, rows):
    data = [dict(zip(columns, r)) for r in rows]
    return {
        "sheet_name": "Sheet1", "data": data, "columns": columns, "dtypes": {},
        "row_count": len(rows), "column_count": len(columns),
    }


def _merged_source(skipped=None) -> list[dict]:
    sheets = {
        "1월.xlsx / Sheet1": _sheet(["코드", "금액"], [["1", 10], ["2", 20]]),
        "2월.xlsx / Sheet1": _sheet(["코드", "금액"], [["1", 30], ["3", 5]]),
        "기준.xlsx / Sheet1": _sheet(["코드", "등급"], [[1, "A"], [2, "B"]]),
    }
    return [{
        "origin": "analysis_worker", "kind": "raw_source",
        "excel": {
            "file_id": "", "filename": "1월.xlsx 외 2개", "sheets": sheets,
            "metadata": {
                "files": ["1월.xlsx", "2월.xlsx", "기준.xlsx"],
                "skipped": skipped or [],
            },
        },
    }]


def _plan(sheets):
    return json.dumps({"filename": "결과.xlsx", "sheets": sheets}, ensure_ascii=False)


async def _generate(gen, llm, analysis_source=None, attachments=None):
    return await gen.generate(
        llm=llm, analysis_source=analysis_source or [],
        attachments=attachments or [], evidence_block="", conversation_block="합쳐줘",
        owner_user_id="7", request_id="req-1",
    )


def _read(store, file_id, sheet=0):
    stored = store.load(file_id)
    return pd.read_excel(io.BytesIO(open(stored.file_path, "rb").read()), sheet_name=sheet)


class TestCatalog:
    @pytest.mark.asyncio
    async def test_each_merged_sheet_is_a_catalog_entry(self, tmp_path):
        gen, _ = _generator(tmp_path)
        llm = _FakeLLM(_plan([{"source": "raw:0", "sheet_name": "a"}]))
        await _generate(gen, llm, _merged_source())
        prompt = llm.prompt_text()
        assert "0. [첨부 분석 analysis_worker] 시트 '1월.xlsx / Sheet1'" in prompt
        assert "2. [첨부 분석 analysis_worker] 시트 '기준.xlsx / Sheet1'" in prompt

    @pytest.mark.asyncio
    async def test_prompt_has_union_join_rules(self, tmp_path):
        gen, _ = _generator(tmp_path)
        llm = _FakeLLM(_plan([{"source": "raw:0", "sheet_name": "a"}]))
        await _generate(gen, llm, _merged_source())
        prompt = llm.prompt_text()
        assert '"op": "union"' in prompt and '"op": "join"' in prompt
        assert "llm 시트로 옮겨 적지 마라" in prompt


class TestUnionJoinEndToEnd:
    @pytest.mark.asyncio
    async def test_union_sheet(self, tmp_path):
        gen, store = _generator(tmp_path)
        llm = _FakeLLM(_plan([{
            "source": "raw:0", "sheet_name": "합본",
            "ops": [{"op": "union", "sources": ["raw:1"], "label_column": "월",
                     "labels": ["1월", "2월"]}],
        }]))
        result = await _generate(gen, llm, _merged_source())
        df = _read(store, result.file_id)
        assert list(df.columns) == ["월", "코드", "금액"]
        assert len(df) == 4
        assert result.used_raw_source is True
        assert result.notes == ()

    @pytest.mark.asyncio
    async def test_join_sheet_with_note_prefixed_by_sheet(self, tmp_path):
        gen, store = _generator(tmp_path)
        llm = _FakeLLM(_plan([{
            "source": "raw:1", "sheet_name": "등급 연결",
            "ops": [{"op": "join", "source": "raw:2", "on": ["코드"]}],
        }]))
        result = await _generate(gen, llm, _merged_source())
        df = _read(store, result.file_id)
        assert list(df["등급"].fillna("")) == ["A", ""]
        assert len(result.notes) == 1
        assert result.notes[0].startswith("시트 '등급 연결': ")
        assert "2행 중 1행" in result.notes[0]

    @pytest.mark.asyncio
    async def test_union_then_join_then_groupby(self, tmp_path):
        gen, store = _generator(tmp_path)
        llm = _FakeLLM(_plan([{
            "source": "raw:0", "sheet_name": "등급별",
            "ops": [
                {"op": "union", "sources": ["raw:1"]},
                {"op": "join", "source": "raw:2", "on": ["코드"], "how": "inner"},
                {"op": "groupby", "by": ["등급"], "agg": [{"col": "금액", "fn": "sum", "as": "합계"}]},
            ],
        }]))
        result = await _generate(gen, llm, _merged_source())
        df = _read(store, result.file_id)
        assert dict(zip(df["등급"], df["합계"])) == {"A": 40, "B": 20}

    @pytest.mark.asyncio
    async def test_join_ratio_from_constructor(self, tmp_path):
        # 오른쪽 키 1이 3번 — 왼쪽 2행 × 1 = 상한 3, 결과 4행 → 거부, 재요청 후에도 실패
        source = _merged_source()
        source[0]["excel"]["sheets"]["기준.xlsx / Sheet1"] = _sheet(
            ["코드", "등급"], [[1, "A"], [1, "A2"], [1, "A3"], [2, "B"]],
        )
        plan = _plan([{
            "source": "raw:0", "sheet_name": "s",
            "ops": [{"op": "join", "source": "raw:2", "on": ["코드"]}],
        }])
        gen, _ = _generator(tmp_path, join_max_row_ratio=1)
        llm = _FakeLLM(plan, plan)
        with pytest.raises(ExcelGenerateError, match="상한"):
            await _generate(gen, llm, source)
        assert "상한" in llm.prompt_text(1)  # 재요청 사유로 전달됨

        gen2, _ = _generator(tmp_path, join_max_row_ratio=2)
        result = await _generate(gen2, _FakeLLM(plan), source)
        assert result.total_rows == 4


class TestSkippedNotes:
    @pytest.mark.asyncio
    async def test_skipped_file_from_analysis_is_noted(self, tmp_path):
        gen, _ = _generator(tmp_path)
        llm = _FakeLLM(_plan([{"source": "raw:0", "sheet_name": "a"}]))
        skipped = [{"file": "3월.xlsx", "reason": "파일이 손상되었습니다"}]
        result = await _generate(gen, llm, _merged_source(skipped))
        assert result.notes == ("⚠️ 「3월.xlsx」은 읽지 못해 제외했습니다: 파일이 손상되었습니다",)

    @pytest.mark.asyncio
    async def test_attachment_parse_failure_is_noted(self, tmp_path):
        parser = MagicMock()
        good = MagicMock()
        good.to_dict.return_value = {"sheets": {"S": _sheet(["a"], [[1]])}}
        parser.parse.side_effect = [good, ValueError("깨진 파일")]
        gen, _ = _generator(tmp_path, excel_parser=parser)
        llm = _FakeLLM(_plan([{"source": "raw:0", "sheet_name": "a"}]))
        attachments = [
            {"type": "excel", "file_path": "/x/a", "file_name": "a.xlsx"},
            {"type": "excel", "file_path": "/x/b", "file_name": "b.xlsx"},
        ]
        result = await _generate(gen, llm, attachments=attachments)
        assert "[첨부 a.xlsx] 시트 'S'" in llm.prompt_text()
        assert result.notes == ("⚠️ 「b.xlsx」은 읽지 못해 제외했습니다: 깨진 파일",)

    @pytest.mark.asyncio
    async def test_single_attachment_label_unchanged(self, tmp_path):
        parser = MagicMock()
        good = MagicMock()
        good.to_dict.return_value = {"sheets": {"S": _sheet(["a"], [[1]])}}
        parser.parse.return_value = good
        gen, _ = _generator(tmp_path, excel_parser=parser)
        llm = _FakeLLM(_plan([{"source": "raw:0", "sheet_name": "a"}]))
        await _generate(gen, llm, attachments=[
            {"type": "excel", "file_path": "/x/a", "file_name": "a.xlsx"},
        ])
        assert "0. [첨부] 시트 'S'" in llm.prompt_text()


# ── excel-join-reject-surface §3.2~§3.5, §8.1 T3~T7 ─────────────────────────
def _dup_source() -> list[dict]:
    source = _merged_source()
    source[0]["excel"]["sheets"]["기준.xlsx / Sheet1"] = _sheet(
        ["코드", "등급"], [[1, "A"], [1, "A2"], [1, "A3"], [2, "B"]],
    )
    return source


_JOIN_PLAN = _plan([{
    "source": "raw:0", "sheet_name": "등급 연결",
    "ops": [{"op": "join", "source": "raw:2", "on": ["코드"]}],
}])
_SPLIT_PLAN = _plan([
    {"source": "raw:0", "sheet_name": "거래"},
    {"source": "raw:2", "sheet_name": "기준"},
])
_PREFIX = (
    "처음 계획한 연산은 상한을 넘어 실행하지 않았고, "
    "다른 방식으로 파일을 만들었습니다"
)


class TestRejectionSurfaced:
    @pytest.mark.asyncio
    async def test_rejected_then_replanned_notes_reason(self, tmp_path):  # T3
        gen, _ = _generator(tmp_path, join_max_row_ratio=1)
        llm = _FakeLLM(_JOIN_PLAN, _SPLIT_PLAN)
        result = await _generate(gen, llm, _dup_source())
        assert result.sheet_count == 2
        notes = [n for n in result.notes if n.startswith(_PREFIX)]
        assert all("결과는 같습니다" not in n for n in result.notes)  # T9
        assert len(notes) == 1
        note = notes[0]
        assert "시트 '등급 연결'" in note and "상한 3행" in note
        assert "「기준.xlsx / Sheet1」" in note
        assert "raw:" not in note and "키를 더 지정" not in note
        assert "raw:2" in llm.prompt_text(1)  # 재요청 문장은 원문 그대로

    @pytest.mark.asyncio
    async def test_first_plan_ok_has_no_rejection_note(self, tmp_path):  # T4
        gen, _ = _generator(tmp_path)
        result = await _generate(gen, _FakeLLM(_SPLIT_PLAN), _dup_source())
        assert result.notes == ()

    @pytest.mark.asyncio
    async def test_parse_failure_retry_has_no_rejection_note(self, tmp_path):  # T5
        gen, _ = _generator(tmp_path)
        llm = _FakeLLM("JSON 이 아님", _SPLIT_PLAN)
        result = await _generate(gen, llm, _dup_source())
        assert len(llm.calls) == 2 and result.notes == ()

    @pytest.mark.asyncio
    async def test_plan_mistake_retry_has_no_rejection_note(self, tmp_path):  # T6
        gen, _ = _generator(tmp_path)
        bad = _plan([{
            "source": "raw:0", "sheet_name": "s",
            "ops": [
                {"op": "pivot", "index": ["코드"], "columns": "코드", "values": "금액"},
            ],
        }])
        llm = _FakeLLM(bad, _SPLIT_PLAN)
        result = await _generate(gen, llm, _dup_source())
        assert len(llm.calls) == 2 and result.notes == ()

    @pytest.mark.asyncio
    async def test_rejected_twice_still_raises(self, tmp_path):  # T7
        gen, _ = _generator(tmp_path, join_max_row_ratio=1)
        with pytest.raises(ExcelGenerateError, match="상한"):
            await _generate(gen, _FakeLLM(_JOIN_PLAN, _JOIN_PLAN), _dup_source())
