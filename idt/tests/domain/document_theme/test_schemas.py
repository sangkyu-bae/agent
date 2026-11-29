"""Domain 테스트: document_theme 스키마 (Design §3.1)."""
from datetime import datetime

import pytest

from src.domain.document_theme.schemas import (
    DocumentTheme,
    HeadingSpec,
    MarginSpec,
    ThemeSpec,
    ThemeVisibility,
)


def _theme(**overrides) -> DocumentTheme:
    base = dict(
        id="theme-1",
        user_id="1",
        name="여신 보고서",
        description="",
        spec=ThemeSpec.default(),
        logo=None,
        logo_mime=None,
        visibility=ThemeVisibility.PRIVATE,
        department_id=None,
        status="active",
        created_at=datetime(2026, 11, 27),
        updated_at=datetime(2026, 11, 27),
    )
    base.update(overrides)
    return DocumentTheme(**base)


class TestThemeSpecDefault:
    def test_default_values_match_design(self):
        spec = ThemeSpec.default()
        assert spec.schema_version == 1
        assert spec.font == "pretendard"
        assert spec.body_size_pt == 10.5
        assert spec.h1 == HeadingSpec(size_pt=20, bold=True)
        assert spec.margin_mm == MarginSpec(top=25, bottom=25, left=20, right=20)
        assert spec.page_size == "A4"
        assert spec.orientation == "portrait"
        assert spec.logo_position == "left"
        assert spec.page_number is True


class TestThemeSpecRoundTrip:
    def test_to_dict_and_back_is_identity(self):
        spec = ThemeSpec.default()
        assert ThemeSpec.from_dict(spec.to_dict()) == spec

    def test_to_dict_is_json_friendly_nested(self):
        data = ThemeSpec.default().to_dict()
        assert data["h2"] == {"size_pt": 14, "bold": True}
        assert data["margin_mm"] == {"top": 25, "bottom": 25, "left": 20, "right": 20}

    def test_unknown_keys_are_ignored(self):
        data = ThemeSpec.default().to_dict()
        data["future_option"] = "x"
        data["h1"]["future"] = 1
        assert ThemeSpec.from_dict(data) == ThemeSpec.default()

    def test_missing_keys_fall_back_to_default(self):
        spec = ThemeSpec.from_dict({"color_heading": "#000000", "h1": {"size_pt": 24}})
        assert spec.color_heading == "#000000"
        assert spec.h1 == HeadingSpec(size_pt=24, bold=True)
        assert spec.body_size_pt == ThemeSpec.default().body_size_pt

    def test_none_input_returns_default(self):
        assert ThemeSpec.from_dict(None) == ThemeSpec.default()


class TestDocumentTheme:
    def test_department_visibility_requires_department_id(self):
        with pytest.raises(ValueError):
            _theme(visibility=ThemeVisibility.DEPARTMENT, department_id=None)

    def test_apply_update_changes_only_given_fields(self):
        theme = _theme()
        new_spec = ThemeSpec.from_dict({"color_accent": "#00FF00"})
        theme.apply_update(name="새 이름", spec=new_spec)
        assert theme.name == "새 이름"
        assert theme.spec.color_accent == "#00FF00"
        assert theme.description == ""

    def test_apply_update_revalidates_invariant(self):
        theme = _theme()
        with pytest.raises(ValueError):
            theme.apply_update(visibility=ThemeVisibility.DEPARTMENT)

    def test_set_logo_and_clear(self):
        theme = _theme()
        theme.set_logo(b"\x89PNGxx", "image/png")
        assert theme.logo == b"\x89PNGxx"
        assert theme.logo_mime == "image/png"
        theme.set_logo(None, None)
        assert theme.logo is None and theme.logo_mime is None

    def test_soft_delete(self):
        theme = _theme()
        theme.soft_delete()
        assert theme.status == "deleted"
        assert theme.is_active is False
