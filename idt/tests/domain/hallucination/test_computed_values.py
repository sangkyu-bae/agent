"""코드 계산 블록 숫자 기준 판정 보정.

Design Ref: grounding-computed-values §3, T-1~T-7·T-10.
"""
from src.domain.hallucination.citation_check import CitationCheck
from src.domain.hallucination.computed_values import (
    RESULT_SHEET_MARKER,
    TABLE_COMPUTE_MARKER,
    backed_by_computed,
    computed_numbers,
    significant_numbers,
)
from src.domain.hallucination.grounding import GroundingVerdict, UnsupportedClaim

# run 297145c4 재현 근거의 축약
SOURCES = "\n\n".join([
    "# 원칙\n- 합계·차이·비율 계산을 직접 하지 않는다.",
    "[table_compute_worker]\n" + "\n".join([
        TABLE_COMPUTE_MARKER,
        "시트 「강남 예금 월별」",
        "지점 | 월 | 상품 | 목표 | 실적",
        "강남 | 2026-01 | 예금 | 1,080 | 1,237",
        "강남 | 2026-06 | 예금 | 1,240 | 1,156",
        "합계 |  |  | 6,840 | 7,367",
    ]),
    "[wiki_read_worker]\n상반기 합계는 확인되지 않습니다. "
    "앞 5행만 보입니다(1080, 1237).",
])
CLAIM_OK = (
    "강남 지점 예금의 상반기(2026-01~06) 실적 합계는 **7,367백만원**입니다. "
    "같은 기간 목표 합계는 6,840백만원입니다."
)


def _verdict(*spans, severity="high", citation_checks=()):
    return GroundingVerdict(
        unsupported_claims=tuple(
            UnsupportedClaim(span=s, reason="근거 없음", severity=severity)
            for s in spans
        ),
        citation_checks=citation_checks,
    )


class TestNumbers:  # T-6
    def test_쉼표와_소수부_정규화(self):
        assert significant_numbers("7,367 과 7367") == ("7367", "7367")
        assert significant_numbers("12.50% 와 12.5%") == ("12.5", "12.5")
        assert significant_numbers("7.0") == ()  # 자릿수 2 — 의미 없음

    def test_두자리_이하는_빼고_퍼센트는_포함(self):
        assert significant_numbers("2026-01~06 에 12개, 15% 증가") == ("2026", "15")

    def test_계산_블록_숫자만_모은다(self):
        nums = computed_numbers(SOURCES)
        assert {"7367", "6840", "1237", "1156"} <= nums
        assert "5" not in nums


class TestBackedBy:  # T-1~T-4
    def test_숫자가_모두_계산_블록에_있으면_True(self):
        assert backed_by_computed(CLAIM_OK, computed_numbers(SOURCES))

    def test_블록에_없는_숫자가_있으면_False(self):
        nums = computed_numbers(SOURCES)
        assert not backed_by_computed("합계는 7,400백만원입니다.", nums)
        mixed = "합계는 7,367 이고 전년 대비 15% 증가."
        assert not backed_by_computed(mixed, nums)

    def test_숫자가_없으면_False(self):
        nums = computed_numbers(SOURCES)
        assert not backed_by_computed("합계는 확인되지 않습니다.", nums)


class TestExcludingComputed:
    def test_재현_주장은_빠진다(self):  # T-1
        result = _verdict(CLAIM_OK).excluding_computed(SOURCES)
        assert result.unsupported_claims == ()

    def test_섞인_주장은_남는다(self):  # T-2·T-4
        bad = _verdict(
            "합계는 7,400백만원입니다.", "합계는 확인되지 않습니다.", CLAIM_OK,
        )
        spans = [c.span for c in bad.excluding_computed(SOURCES).unsupported_claims]
        assert spans == ["합계는 7,400백만원입니다.", "합계는 확인되지 않습니다."]

    def test_계산_블록이_없으면_그대로(self):  # T-5
        verdict = _verdict(CLAIM_OK)
        no_block = SOURCES.replace(TABLE_COMPUTE_MARKER, "[표]")
        assert verdict.excluding_computed(no_block) is verdict

    def test_블록_끝_빈줄_뒤_숫자는_제외(self):  # T-7
        sources = f"[excel]\n{RESULT_SHEET_MARKER}\n합계 | 7,367\n\n[wiki]\n목표 9,999"
        nums = computed_numbers(sources)
        assert "7367" in nums and "9999" not in nums
        result = _verdict("실적 7,367").excluding_computed(sources)
        assert result.unsupported_claims == ()

    def test_인용_검증_결과_보존(self):  # T-10
        checks = (CitationCheck(pair_id="p1", supported=True),)
        verdict = _verdict(CLAIM_OK, citation_checks=checks)
        result = verdict.excluding_computed(SOURCES)
        assert result.citation_checks == checks


# Act-1 (Check G-1): run 016578a8 — 계산 블록이 1행이고 주장에 질문·위키의 연도가 섞임
ONE_ROW_SOURCES = "\n\n".join([
    "[현재 날짜]\n- 2026-12-04 (금)",
    "[table_compute_worker]\n" + "\n".join([
        TABLE_COMPUTE_MARKER,
        "시트 「강남 예금 상반기 합계」",
        "지점 | 상품 | 상반기 실적 합계(백만원)",
        "강남 | 예금 | 7,367",
    ]),
    "[wiki_read_worker]\n| 강남 | 2026-01 | 예금 | 1080 | 1237 |",
    "강남 지점 예금 실적의 상반기 합계는 얼마야?",
])
CLAIM_WITH_YEAR = (
    "강남 지점 예금의 상반기(2026-01~06) 실적 합계는 **7,367백만원**입니다."
)


class TestAct1KnownNumbers:
    def test_근거_다른_곳의_연도가_섞여도_빠진다(self):  # T-11
        result = _verdict(CLAIM_WITH_YEAR).excluding_computed(ONE_ROW_SOURCES)
        assert result.unsupported_claims == ()

    def test_근거_어디에도_없는_숫자가_있으면_남는다(self):  # T-12
        claim = "2026년 실적 합계는 7,367백만원으로 전년 6,900백만원보다 많습니다."
        result = _verdict(claim).excluding_computed(ONE_ROW_SOURCES)
        assert [c.span for c in result.unsupported_claims] == [claim]

    def test_계산_블록_숫자가_없으면_남는다(self):  # T-13
        claim = "2026-01 실적은 1,237백만원입니다."
        result = _verdict(claim).excluding_computed(ONE_ROW_SOURCES)
        assert [c.span for c in result.unsupported_claims] == [claim]

    def test_known_인자로_판단한다(self):  # T-14
        computed = computed_numbers(ONE_ROW_SOURCES)
        assert not backed_by_computed(CLAIM_WITH_YEAR, computed)
        known = computed | {"2026"}
        assert backed_by_computed(CLAIM_WITH_YEAR, computed, known)
