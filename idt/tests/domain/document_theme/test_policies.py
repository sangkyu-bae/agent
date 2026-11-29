"""Domain 테스트: document_theme 정책 (Design §3.4·§6·§7, 테스트 #1·#9·#10)."""
import base64
import dataclasses

import pytest

from src.domain.document_theme.exceptions import (
    InvalidThemeLogoError,
    InvalidThemeSpecError,
)
from src.domain.document_theme.fonts import THEME_FONTS
from src.domain.document_theme.policies import (
    ThemeAccessInput,
    ThemeLogoPolicy,
    ThemeMetaPolicy,
    ThemeSpecPolicy,
    ThemeVisibilityPolicy,
)
from src.domain.document_theme.schemas import HeadingSpec, MarginSpec, ThemeSpec

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def _spec(**overrides) -> ThemeSpec:
    return dataclasses.replace(ThemeSpec.default(), **overrides)


def _data_url(mime: str, data: bytes) -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode()


class TestFonts:
    def test_registry_has_two_fonts(self):
        assert set(THEME_FONTS) == {"pretendard", "noto_sans_kr"}

    def test_pretendard_is_embedded_noto_is_system(self):
        assert THEME_FONTS["pretendard"].embed is True
        assert THEME_FONTS["noto_sans_kr"].embed is False
        assert THEME_FONTS["noto_sans_kr"].pdf_family == "Noto Sans CJK KR"

    def test_word_family_is_malgun_gothic(self):
        assert {f.docx_family for f in THEME_FONTS.values()} == {"Malgun Gothic"}


class TestThemeSpecPolicy:
    def test_default_is_valid(self):
        assert ThemeSpecPolicy.clean(ThemeSpec.default()) == ThemeSpec.default()

    def test_colors_normalized_to_upper(self):
        cleaned = ThemeSpecPolicy.clean(_spec(color_heading="#1f3864"))
        assert cleaned.color_heading == "#1F3864"

    @pytest.mark.parametrize(
        "overrides, field",
        [
            ({"body_size_pt": 7.9}, "body_size_pt"),
            ({"body_size_pt": 14.1}, "body_size_pt"),
            ({"line_height": 0.9}, "line_height"),
            ({"line_height": 2.6}, "line_height"),
            ({"h1": HeadingSpec(size_pt=9, bold=True)}, "h1"),
            ({"h3": HeadingSpec(size_pt=33, bold=True)}, "h3"),
            ({"margin_mm": MarginSpec(top=4, bottom=25, left=20, right=20)}, "margin_mm"),
            ({"margin_mm": MarginSpec(top=25, bottom=25, left=20, right=51)}, "margin_mm"),
            ({"color_accent": "red"}, "color_accent"),
            ({"color_accent": "#12345"}, "color_accent"),
            ({"table_header_bg": "#GGGGGG"}, "table_header_bg"),
            ({"font": "comic_sans"}, "font"),
            ({"page_size": "A3"}, "page_size"),
            ({"orientation": "diagonal"}, "orientation"),
            ({"logo_position": "center"}, "logo_position"),
            ({"header_text": "가" * 61}, "header_text"),
            ({"footer_text": "가" * 61}, "footer_text"),
            ({"header_text": "줄\n바꿈"}, "header_text"),
            ({"footer_text": "탭\t문자"}, "footer_text"),
            ({"schema_version": 2}, "schema_version"),
            ({"page_number": "yes"}, "page_number"),
            ({"body_size_pt": True}, "body_size_pt"),
            ({"body_size_pt": "10"}, "body_size_pt"),
        ],
    )
    def test_rejects_out_of_range(self, overrides, field):
        with pytest.raises(InvalidThemeSpecError) as exc:
            ThemeSpecPolicy.clean(_spec(**overrides))
        assert field in str(exc.value)

    def test_boundaries_are_inclusive(self):
        spec = _spec(
            body_size_pt=8, line_height=2.5,
            h1=HeadingSpec(size_pt=32, bold=False),
            margin_mm=MarginSpec(top=5, bottom=50, left=5, right=50),
            header_text="가" * 60, footer_text="",
        )
        assert ThemeSpecPolicy.clean(spec) == spec

    def test_int_values_are_accepted(self):
        assert ThemeSpecPolicy.clean(_spec(body_size_pt=10)).body_size_pt == 10


class TestThemeMetaPolicy:
    def test_name_required(self):
        with pytest.raises(ValueError):
            ThemeMetaPolicy.validate_name("  ")

    def test_name_max_100(self):
        ThemeMetaPolicy.validate_name("가" * 100)
        with pytest.raises(ValueError):
            ThemeMetaPolicy.validate_name("가" * 101)

    def test_description_max_500(self):
        with pytest.raises(ValueError):
            ThemeMetaPolicy.validate_description("가" * 501)

    def test_visibility(self):
        ThemeMetaPolicy.validate_visibility("public", None)
        with pytest.raises(ValueError):
            ThemeMetaPolicy.validate_visibility("everyone", None)
        with pytest.raises(ValueError):
            ThemeMetaPolicy.validate_visibility("department", None)


class TestThemeLogoPolicy:
    def test_parses_png(self):
        data, mime = ThemeLogoPolicy.parse_data_url(_data_url("image/png", PNG), max_kb=200)
        assert data == PNG and mime == "image/png"

    def test_parses_jpeg(self):
        _, mime = ThemeLogoPolicy.parse_data_url(_data_url("image/jpeg", JPEG), max_kb=200)
        assert mime == "image/jpeg"

    @pytest.mark.parametrize(
        "url",
        [
            _data_url("image/gif", b"GIF89a" + b"\x00" * 10),
            _data_url("image/png", JPEG),            # MIME 위조
            _data_url("image/jpeg", PNG),
            "data:image/png;base64,@@@not-base64@@@",
            "https://example.com/logo.png",
            "data:image/png,rawdata",
        ],
    )
    def test_rejects_invalid(self, url):
        with pytest.raises(InvalidThemeLogoError):
            ThemeLogoPolicy.parse_data_url(url, max_kb=200)

    def test_rejects_over_size(self):
        big = PNG + b"\x00" * (201 * 1024)
        with pytest.raises(InvalidThemeLogoError):
            ThemeLogoPolicy.parse_data_url(_data_url("image/png", big), max_kb=200)

    def test_to_data_url_round_trip(self):
        url = ThemeLogoPolicy.to_data_url(PNG, "image/png")
        assert ThemeLogoPolicy.parse_data_url(url, max_kb=200) == (PNG, "image/png")


def _ctx(**overrides) -> ThemeAccessInput:
    base = dict(
        owner_id="1", visibility="private", department_id=None,
        viewer_user_id="1", viewer_department_ids=[], viewer_role="user",
    )
    base.update(overrides)
    return ThemeAccessInput(**base)


class TestThemeVisibilityPolicy:
    def test_owner_can_access_edit_delete(self):
        ctx = _ctx()
        assert ThemeVisibilityPolicy.can_access(ctx)
        assert ThemeVisibilityPolicy.can_edit(ctx)
        assert ThemeVisibilityPolicy.can_delete(ctx)

    def test_private_hidden_from_others(self):
        assert not ThemeVisibilityPolicy.can_access(_ctx(viewer_user_id="2"))

    def test_public_visible_not_editable(self):
        ctx = _ctx(visibility="public", viewer_user_id="2")
        assert ThemeVisibilityPolicy.can_access(ctx)
        assert not ThemeVisibilityPolicy.can_edit(ctx)

    def test_department_same_vs_other(self):
        same = _ctx(visibility="department", department_id="d1",
                    viewer_user_id="2", viewer_department_ids=["d1"])
        other = _ctx(visibility="department", department_id="d1",
                     viewer_user_id="2", viewer_department_ids=["d2"])
        assert ThemeVisibilityPolicy.can_access(same)
        assert not ThemeVisibilityPolicy.can_access(other)

    def test_admin_can_delete_not_edit(self):
        ctx = _ctx(viewer_user_id="9", viewer_role="admin", visibility="public")
        assert ThemeVisibilityPolicy.can_delete(ctx)
        assert not ThemeVisibilityPolicy.can_edit(ctx)
