"""extractor-tokenize-style-skip §8.5 SC-5: 점검 스크립트 판정 (순수 함수)."""
from scripts.scan_hidden_template_tokens import AffectedTemplate, find_affected


def test_reports_only_templates_with_hidden_tokens():
    rows = [
        ("t1", "a1", "여신심의서", "active",
         "<style>@page { size: 8.5in {{m}}in }</style><p>11월</p>"),
        ("t2", "a2", "정상", "active",
         "<style>@page { size: 8.5in 11in }</style><p>{{m}}월</p>"),
        ("t3", "a3", "빈 양식", "active", None),
    ]
    assert find_affected(rows) == [
        AffectedTemplate("t1", "a1", "여신심의서", "active", ["m"]),
    ]
