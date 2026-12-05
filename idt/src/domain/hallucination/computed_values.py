"""코드 계산 블록 숫자 — 근거 판정기 오판 보정용 결정적 규칙.

Design Ref: grounding-computed-values §3.1.

표 계산·엑셀 생성 워커는 코드가 계산한 값을 고정 머리말 블록으로 내보낸다.
판정기(LLM)가 같은 근거의 "확인되지 않음" 문구에 끌려 이 값을 근거 없음으로
판정하는 일이 있어(run 297145c4), 주장 안의 의미 있는 숫자가 모두 계산 블록에
있으면 근거가 있는 것으로 본다. 보수적: 숫자가 없거나 하나라도 밖이면 손대지 않는다.
"""
import re

# 코드가 계산한 값을 싣는 워커 출력 머리말 — 생산(컴파일러)·소비(판정 보정)가 공유한다.
TABLE_COMPUTE_MARKER = "[표 계산 결과]"
RESULT_SHEET_MARKER = "[결과 시트 값]"
COMPUTED_MARKERS = (TABLE_COMPUTE_MARKER, RESULT_SHEET_MARKER)

# 쉼표 그룹 숫자를 먼저 잡고, 그다음 일반 숫자. 앞뒤가 숫자·점·쉼표면 잘린 조각이다.
_NUMBER = re.compile(
    r"(?<![\d.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d,])"
)
_PERCENT_AFTER = re.compile(r"^\s?%")
_MIN_DIGITS = 3


def _normalize(token: str) -> str:
    value = token.replace(",", "")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    return value


def _digit_count(value: str) -> int:
    return sum(ch.isdigit() for ch in value)


def significant_numbers(text: str) -> tuple[str, ...]:
    """판단에 쓰는 숫자 — 자릿수 3 이상, 또는 바로 뒤에 % 가 붙은 수 (정규화 값)."""
    found: list[str] = []
    for match in _NUMBER.finditer(text or ""):
        value = _normalize(match.group())
        is_rate = bool(_PERCENT_AFTER.match(text[match.end():]))
        if is_rate or _digit_count(value) >= _MIN_DIGITS:
            found.append(value)
    return tuple(found)


def _blocks(sources: str) -> list[str]:
    """머리말 다음부터 빈 줄 또는 끝까지 — 머리말이 여러 번이면 모두."""
    blocks: list[str] = []
    for marker in COMPUTED_MARKERS:
        start = sources.find(marker)
        while start != -1:
            body_start = start + len(marker)
            end = sources.find("\n\n", body_start)
            blocks.append(sources[body_start: end if end != -1 else len(sources)])
            start = sources.find(marker, body_start)
    return blocks


def _numbers_in(text: str) -> frozenset[str]:
    return frozenset(_normalize(m.group()) for m in _NUMBER.finditer(text))


def computed_numbers(sources: str) -> frozenset[str]:
    """근거 안 계산 블록의 정규화 숫자 집합 (자릿수 무관 — 비교용)."""
    numbers: set[str] = set()
    for block in _blocks(sources or ""):
        numbers |= _numbers_in(block)
    return frozenset(numbers)


def source_numbers(sources: str) -> frozenset[str]:
    """근거 전체의 정규화 숫자 집합 — 질문·위키·날짜 등 글자로 있는 수."""
    return _numbers_in(sources or "")


def backed_by_computed(
    span: str, computed: frozenset[str], known: frozenset[str] | None = None,
) -> bool:
    """계산 블록 숫자가 1개 이상 있고, 나머지 의미 있는 숫자도 모두 근거에 있으면 True.

    Act-1 (Check G-1): 주장은 질문의 기간(2026-01~06)을 되풀이하는 일이 많아
    '모두 계산 블록' 기준이면 보정이 꺼졌다. 근거 어디에도 없는 수가 하나라도
    있으면 여전히 False — 지어낸 숫자는 걸린다.
    """
    wanted = significant_numbers(span)
    allowed = computed | (known or frozenset())
    return (
        any(value in computed for value in wanted)
        and all(value in allowed for value in wanted)
    )
