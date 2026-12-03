"""이번 턴 파일 다운로드 링크 추출·덧붙임.

answer-download-link-guard Design §3.1, T-1~T-4.
"""
from langchain_core.messages import AIMessage, HumanMessage
from src.application.agent_builder.answer_file_links import (
    FileLink,
    append_missing_file_links,
    extract_file_links,
    missing_file_links,
    turn_file_links,
)
from src.application.image_generation.answer_links import FILES_PATH_PREFIX as P

XLSX = "a" * 32
PPTX = "b" * 32
PDF = "c" * 32
IMG = "d" * 32
OLD = "e" * 32


def _excel_out(fid: str = XLSX, name: str = "실적.xlsx") -> str:
    return f"엑셀 「{name}」 생성 완료 (시트 5개, 243행)\n다운로드: [{name}]({P}{fid})"


class TestExtractFileLinks:  # T-1
    def test_labels_image_and_duplicates(self):
        text = (
            f"다운로드: [보고.pptx]({P}{PPTX})\n"
            f"PDF: [보고.pdf]({P}{PDF})\n"
            f"![배너.png]({P}{IMG})\n"
            f"다시 한번 [보고.pptx]({P}{PPTX})"
        )
        assert extract_file_links(text) == [
            FileLink("보고.pptx", PPTX), FileLink("보고.pdf", PDF),
        ]

    def test_ignores_external_and_empty(self):
        assert extract_file_links("[x](https://example.com/a)") == []
        assert extract_file_links("") == []


class TestAppendMissing:  # T-2
    def test_appends_missing(self):
        out = append_missing_file_links("만들었습니다.", [FileLink("실적.xlsx", XLSX)])
        assert out == f"만들었습니다.\n\n다운로드: [실적.xlsx]({P}{XLSX})"

    def test_present_with_other_label_unchanged(self):
        answer = f"[여기서 받기]({P}{XLSX})"
        links = [FileLink("실적.xlsx", XLSX)]
        assert append_missing_file_links(answer, links) == answer

    def test_empty_answer_gets_links_only(self):
        out = append_missing_file_links(
            "", [FileLink("a.xlsx", XLSX), FileLink("b.pdf", PDF)]
        )
        assert out == f"다운로드: [a.xlsx]({P}{XLSX})\n다운로드: [b.pdf]({P}{PDF})"

    def test_no_links_unchanged(self):
        assert append_missing_file_links("답", []) == "답"


class TestMissingFileLinks:  # Act-1 G-1: 덧붙임·로그가 같은 판정을 쓴다
    def test_bare_id_without_prefix_counts_as_missing(self):
        links = [FileLink("실적.xlsx", XLSX), FileLink("p.pdf", PDF)]
        answer = f"파일 id {XLSX} 참고. [p]({P}{PDF})"
        assert missing_file_links(answer, links) == [FileLink("실적.xlsx", XLSX)]
        assert append_missing_file_links(answer, links).endswith(
            f"다운로드: [실적.xlsx]({P}{XLSX})"
        )


class TestTurnFileLinks:  # T-3, T-4
    def test_only_after_last_user_message(self):
        messages = [
            HumanMessage(content="엑셀 만들어줘"),
            AIMessage(content=_excel_out(OLD), name="excel_export_worker"),
            AIMessage(content=f"만들었습니다. [실적.xlsx]({P}{OLD})"),
            AIMessage(
                content=f"(이전 턴 수집 데이터) {P}{OLD}", name="wiki_read_worker",
            ),
            HumanMessage(content="소수 둘째 자리로 다시"),
            AIMessage(content=_excel_out(XLSX), name="excel_export_worker"),
            AIMessage(content="다시 만들었습니다."),
        ]
        assert turn_file_links(messages) == [FileLink("실적.xlsx", XLSX)]

    def test_no_user_message_scans_all(self):
        messages = [AIMessage(content=_excel_out(XLSX), name="excel_export_worker")]
        assert turn_file_links(messages) == [FileLink("실적.xlsx", XLSX)]

    def test_dict_and_block_content(self):
        messages = [
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": _excel_out(XLSX)},
            AIMessage(content=[{"type": "text", "text": f"PDF: [p.pdf]({P}{PDF})"}]),
        ]
        assert turn_file_links(messages) == [
            FileLink("실적.xlsx", XLSX), FileLink("p.pdf", PDF),
        ]

    def test_empty(self):
        assert turn_file_links([]) == []
