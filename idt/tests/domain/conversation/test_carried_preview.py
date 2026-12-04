"""구조 원천 미리보기 렌더.

followup-reinjection-trim Design §3.1, T-1~T-3.
"""
from src.domain.conversation.analysis_snapshot_policy import AnalysisSnapshotPolicy


def _excel(rows: int = 144) -> dict:
    data = [{"지점": f"지점{i}", "실적": i} for i in range(rows)]
    return {
        "filename": "wiki_read",
        "sheets": {
            "표1": {"columns": ["지점", "실적"], "data": data, "row_count": rows},
        },
    }


def _src(rows: int = 144) -> dict:
    return {"origin": "wiki_read_worker", "kind": "raw_source", "excel": _excel(rows)}


class TestRenderRawSourceMaxRows:  # T-1
    def test_max_rows_limits_sample(self):
        body = AnalysisSnapshotPolicy().render_raw_source(_excel(), max_rows=5)
        lines = body.splitlines()
        assert lines[0] == "[원천 데이터: wiki_read]"
        assert lines[1] == "# 시트 표1 (144행 × 2열)"
        assert lines[2] == "지점,실적"
        assert lines[3:8] == [f"지점{i},{i}" for i in range(5)]
        assert lines[8] == "... (총 144행 중 5행)"

    def test_default_unchanged(self):
        policy = AnalysisSnapshotPolicy(raw_source_max_rows=200)
        assert "지점143,143" in policy.render_raw_source(_excel())


class TestPreviewNeeded:  # Act-2: 글자 사본이 이미 잘리는 원천만 축소
    def test_small_table_fits(self):
        assert AnalysisSnapshotPolicy().carried_preview_needed(_src(144)) is False

    def test_over_row_cap_needs_preview(self):
        policy = AnalysisSnapshotPolicy(raw_source_max_rows=200)
        assert policy.carried_preview_needed(_src(250)) is True

    def test_over_char_cap_needs_preview(self):
        policy = AnalysisSnapshotPolicy(raw_source_max_chars=500)
        assert policy.carried_preview_needed(_src(144)) is True

    def test_malformed_not_needed(self):
        assert AnalysisSnapshotPolicy().carried_preview_needed({"origin": "x"}) is False


class TestRenderCarriedPreview:  # T-2, T-3
    def test_preview_with_note(self):
        body = AnalysisSnapshotPolicy().render_carried_preview(_src())
        assert "지점4,4" in body and "지점5,5" not in body
        assert "전체 144행은 엑셀 생성 단계에 구조로 전달됩니다" in body
        assert "원천을 다시 읽거나 계산 워커" in body
        assert len(body) < 400

    def test_malformed_returns_none(self):
        policy = AnalysisSnapshotPolicy()
        assert policy.render_carried_preview({"origin": "x"}) is None
        assert policy.render_carried_preview({"excel": {"sheets": "bad"}}) is None

    def test_rows_setting(self):
        body = AnalysisSnapshotPolicy(carried_preview_rows=2).render_carried_preview(
            _src()
        )
        assert "지점1,1" in body and "지점2,2" not in body
