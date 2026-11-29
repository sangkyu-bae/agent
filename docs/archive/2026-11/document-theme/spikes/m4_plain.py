"""비교용: 테마 없이 기존 경로(임베더만)로 같은 견본 HTML을 만든다. cwd = idt (master 또는 worktree)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())
from src.config import settings  # noqa: E402
from src.infrastructure.document_font.factory import create_html_font_embedder  # noqa: E402

PREVIEW = (
    "<h1>테마 미리보기 보고서</h1><h2>1. 개요</h2>"
    "<p>이 문서는 테마 적용 결과를 확인하기 위한 견본입니다. 본문 글꼴과 줄 간격.</p>"
    "<ul><li>첫째 확인 항목</li></ul>"
)


class _Log:
    def __getattr__(self, n):
        return lambda *a, **k: None


out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
html = create_html_font_embedder(settings, _Log()).wrap(PREVIEW, "req").html
(out / "plain_input.html").write_text(html, encoding="utf-8")
print("ok", len(html))
