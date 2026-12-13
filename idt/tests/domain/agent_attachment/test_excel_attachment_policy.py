"""엑셀 첨부 턴 단위 정책 테스트 — excel-multi-source-join Design §4.2."""
import pytest

from src.domain.agent_attachment.exceptions import (
    AttachmentError,
    TooManyExcelsError,
)
from src.domain.agent_attachment.policies import ExcelAttachmentPolicy


class TestExcelValidateCount:
    @pytest.mark.parametrize("count", [0, 1, 5])
    def test_within_limit_passes(self, count: int) -> None:
        ExcelAttachmentPolicy.validate_count(count, max_count=5)

    def test_over_limit_raises_with_limit_in_message(self) -> None:
        with pytest.raises(TooManyExcelsError, match="최대 5개"):
            ExcelAttachmentPolicy.validate_count(6, max_count=5)

    def test_error_is_attachment_error(self) -> None:
        assert issubclass(TooManyExcelsError, AttachmentError)


class TestExcelCount:
    def test_counts_only_excel(self) -> None:
        attachments = [
            {"type": "excel"}, {"type": "image"}, {"type": "excel"}, {},
        ]
        assert ExcelAttachmentPolicy.count(attachments) == 2

    def test_none_is_zero(self) -> None:
        assert ExcelAttachmentPolicy.count(None) == 0
