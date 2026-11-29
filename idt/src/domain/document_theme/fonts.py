"""테마 글꼴 레지스트리 (Design §3.4, D14·D15).

- PDF: embed=True 글꼴은 idt HtmlFontEmbedder가 서브셋 임베드, False는 변환 컨테이너의
  시스템 글꼴(fonts-noto-cjk)을 쓴다.
- Word: 받는 PC에 있어야 하므로 1차는 모두 맑은 고딕으로 저장한다.
글꼴 추가는 이 레지스트리와 폰트 파일 추가로 한다.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ThemeFont:
    key: str
    label: str
    pdf_family: str
    embed: bool
    docx_family: str


THEME_FONTS: dict[str, ThemeFont] = {
    "pretendard": ThemeFont(
        key="pretendard",
        label="Pretendard",
        pdf_family="Pretendard",
        embed=True,
        docx_family="Malgun Gothic",
    ),
    "noto_sans_kr": ThemeFont(
        key="noto_sans_kr",
        label="Noto Sans KR",
        pdf_family="Noto Sans CJK KR",
        embed=False,
        docx_family="Malgun Gothic",
    ),
}
