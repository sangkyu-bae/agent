"""테마 미리보기 견본 HTML (Design §4.2 preview).

문서생성기 허용 태그(GENERATE_GUIDELINES 5번)만 쓴다 — 실제 생성 문서와 같은 조건에서
테마를 확인하기 위함. 2쪽 분량이 되도록 섹션을 둔다(머리글·바닥글·쪽 번호 확인용).
"""

_PARAGRAPH = (
    "<p>이 문서는 테마 적용 결과를 확인하기 위한 견본입니다. 본문 글꼴과 줄 간격, "
    "<strong>강조 문구</strong>의 색, <em>기울임</em> 표현을 이 문단에서 확인할 수 있습니다.</p>"
)

_ROWS = "".join(
    f"<tr><td>항목 {i}</td><td>{i * 1250:,}원</td><td>2026-11-{i:02d}</td></tr>"
    for i in range(1, 7)
)

PREVIEW_HTML = (
    "<h1>테마 미리보기 보고서</h1>"
    "<h2>1. 개요</h2>" + _PARAGRAPH * 2
    + "<h3>1.1 배경</h3>" + _PARAGRAPH
    + "<ul><li>첫째 확인 항목</li><li>둘째 확인 항목</li></ul>"
    "<h2>2. 주요 수치</h2>"
    "<table><thead><tr><th>구분</th><th>금액</th><th>일자</th></tr></thead>"
    f"<tbody>{_ROWS}</tbody></table>"
    "<h2>3. 세부 내용</h2>" + _PARAGRAPH * 6
    + "<h2>4. 결론</h2>" + _PARAGRAPH * 6
)
