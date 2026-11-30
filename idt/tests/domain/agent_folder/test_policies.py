"""agent_folder 도메인 정책 — sidebar-agent-folders Design §3.1 (B1)."""

import pytest

from src.domain.agent_folder.errors import FolderNameInvalidError
from src.domain.agent_folder.policies import FolderLimitPolicy, FolderNamePolicy


class TestFolderNamePolicy:
    def test_strips_surrounding_spaces(self):
        assert FolderNamePolicy.normalize("  심사  ") == "심사"

    def test_rejects_empty(self):
        with pytest.raises(FolderNameInvalidError):
            FolderNamePolicy.normalize("")

    def test_rejects_whitespace_only(self):
        with pytest.raises(FolderNameInvalidError):
            FolderNamePolicy.normalize("   ")

    def test_accepts_max_length(self):
        name = "가" * 30
        assert FolderNamePolicy.normalize(name) == name

    def test_rejects_over_max_length(self):
        with pytest.raises(FolderNameInvalidError):
            FolderNamePolicy.normalize("가" * 31)

    def test_length_is_checked_after_strip(self):
        assert FolderNamePolicy.normalize(" " + "a" * 30 + " ") == "a" * 30


class TestFolderLimitPolicy:
    def test_allows_below_limit(self):
        assert FolderLimitPolicy.can_create(49) is True

    def test_blocks_at_limit(self):
        assert FolderLimitPolicy.can_create(50) is False
