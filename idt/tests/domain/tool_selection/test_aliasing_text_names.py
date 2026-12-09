"""자유 문장 속 번호 → 도구 이름 — wizard-tool-dependencies module-5 실측 결함.

역할 계획기 지침에 "현재가는 t6 도구를 사용하여" 처럼 번호가 그대로 남았다.
번호는 프롬프트 안에서만 의미가 있으므로 출력 문장에서는 도구 이름으로 바꾼다.
"""
from pydantic import BaseModel
from src.domain.tool_selection.aliasing import (
    build_alias_book,
    rename_aliases_in,
    rename_aliases_in_text,
)
from src.domain.tool_selection.schemas import ToolCandidate, ToolSource


def _book():
    return build_alias_book([
        ToolCandidate(tool_id="internal:document_generator", name="문서생성기",
                      description="d"),
        ToolCandidate(tool_id="mcp:kis:get_quote", name="kis_get_quote",
                      description="d", source=ToolSource.MCP, server_name="kis"),
        ToolCandidate(tool_id="mcp:kis:get_price_history", name="x",
                      description="d", source=ToolSource.MCP, server_name="kis"),
    ])


class TestRenameAliasesInText:
    def test_bare_and_bracketed_alias_become_name(self):
        text = "현재가는 t2 도구를, 흐름은 [t3]를 쓰고 T1 로 보고서를 만든다"
        assert rename_aliases_in_text(_book(), text) == (
            "현재가는 get_quote 도구를, 흐름은 get_price_history를 쓰고 "
            "문서생성기 로 보고서를 만든다"
        )

    def test_alias_followed_by_same_name_not_duplicated(self):
        text = "[t2] get_quote 로 조회하고 t3(get_price_history)로 흐름을 본다"
        assert rename_aliases_in_text(_book(), text) == (
            "get_quote 로 조회하고 get_price_history로 흐름을 본다"
        )

    def test_unknown_alias_and_lookalikes_untouched(self):
        text = "t9 는 없다. t2x, at2, 2t2, 3t 은 번호가 아니다. 단위 t1000 도 아니다"
        assert rename_aliases_in_text(_book(), text) == text

    def test_empty_and_none_safe(self):
        assert rename_aliases_in_text(_book(), "") == ""


class _Inner(BaseModel):
    how: str
    tags: list[str] = []


class _Outer(BaseModel):
    title: str
    items: list[_Inner] = []
    count: int = 0


def test_rename_aliases_in_model_walks_strings_in_place():
    obj = _Outer(title="t1 작성", items=[_Inner(how="t2 호출", tags=["[t3]"])], count=3)
    rename_aliases_in(_book(), obj)
    assert obj.title == "문서생성기 작성"
    assert obj.items[0].how == "get_quote 호출"
    assert obj.items[0].tags == ["get_price_history"]
    assert obj.count == 3
