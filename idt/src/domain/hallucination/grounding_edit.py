"""근거 판정 결과 반영 — 재작성 사유와 상한 초과 시 문장 제거.

Design Ref: draft-grounding-check v0.2 §3.3 (D-07).
"""
import re

from src.domain.hallucination.grounding import UnsupportedClaim

_TERMINATOR = re.compile(r"[.?!。](?=\s|$)")
_NUMBERED_ITEM = re.compile(r"(?m)^[ \t]*\d+[.)]")
_PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n")
_LIST_ITEM_START = re.compile(r"\n(?=[ \t]*(?:[-*•·]|\d+[.)])[ \t])")
_BLANK_RUN = re.compile(r"\n[ \t]*\n(?:[ \t]*\n)*")
_FENCE_MARK = re.compile(r"(?m)^[ \t]*```")


class GroundingEditPolicy:
    @staticmethod
    def feedback(previous: str, claims: list[UnsupportedClaim] | tuple) -> str:
        """재작성 지시. 주장 원문을 담는다 — LLM 입력 전용(로그 금지)."""
        lines = "\n".join(f'- "{c.span}" — {c.reason}' for c in claims)
        return (
            "[근거 검토 결과] 직전 글의 다음 내용은 제공된 근거"
            "(지침·위키·조회 결과·대화)로 확인되지 않습니다:\n"
            f"{lines}\n"
            "이 내용과 그것을 안내하는 문장을 빼거나, 값 없이 안내하도록"
            "(예: '고객센터로 문의해 주세요') 다시 작성하세요.\n"
            "근거로 확인된 나머지 내용과 어조는 유지하세요.\n\n"
            f"[직전 글]\n{previous}"
        )

    @classmethod
    def strip_sentences(cls, text: str, claims: list[UnsupportedClaim] | tuple) -> str:
        """span 을 포함한 문장을 제거한다. 원문에 없는 span 은 무시(오삭제 방지).

        문장 경계는 글 전체 기준이다 — 마침표류, 빈 줄, 목록 항목 시작.
        L3 실측: 초안이 문장 중간에 '  \\n' 으로 줄을 바꿔, 줄 단위로 자르면
        "가능 여부는" 같은 조각이 남았다.
        """
        # reference-direct-answer §8.2: 코드 펜스(```json 판단 블록 등) 안은
        # 지우지 않는다
        fences = cls._fence_ranges(text)
        matches = [
            m for c in claims if c.span.strip()
            for m in cls._span_pattern(c.span).finditer(text)
            if not any(s <= m.start() < e for s, e in fences)
        ]
        if not matches:
            return text
        # 펜스 경계도 문장 경계로 둔다 — 펜스 밖 문장 제거가 펜스 안으로 번지지 않게
        bounds = sorted({*cls._boundaries(text), *(p for r in fences for p in r)})
        ranges = sorted(cls._enclosing(bounds, m.start(), m.end()) for m in matches)
        out, cursor = [], 0
        for start, end in ranges:
            if start >= cursor:
                out.append(text[cursor:start])
            cursor = max(cursor, end)
        out.append(text[cursor:])
        return _BLANK_RUN.sub("\n\n", "".join(out)).strip()

    @staticmethod
    def _span_pattern(span: str) -> re.Pattern:
        """공백 차이만 흡수한 원문 일치 — 판정기는 줄 끝 공백('  \\n')을 빼고 인용한다."""
        return re.compile(r"\s+".join(re.escape(token) for token in span.split()))

    @classmethod
    def sentence_spans(cls, text: str) -> list[tuple[int, int]]:
        """문장 구간 [start, end) 목록 — 문장 제거와 같은 경계(공백뿐인 구간 제외).

        answer-citation-verification D-06: 인용 파서가 이 경계를 그대로 써야
        판정한 문장과 문장 제거 후 남은 문장이 같은 단위로 맞는다.
        """
        bounds = cls._boundaries(text)
        return [
            (start, end) for start, end in zip(bounds, bounds[1:])
            if text[start:end].strip()
        ]

    @staticmethod
    def _boundaries(text: str) -> list[int]:
        """문장이 시작·끝날 수 있는 위치. 번호 목록의 '1.' 은 끝 경계가 아니다."""
        numbering = {m.end() - 1 for m in _NUMBERED_ITEM.finditer(text)}
        points = {0, len(text)}
        points.update(m.end() for m in _TERMINATOR.finditer(text) if m.start() not in numbering)
        for m in _PARAGRAPH_BREAK.finditer(text):
            points.update((m.start(), m.end()))
        points.update(m.start() for m in _LIST_ITEM_START.finditer(text))
        return sorted(points)

    @staticmethod
    def _fence_ranges(text: str) -> list[tuple[int, int]]:
        """``` 로 열고 닫는 구간 [start, end). 닫히지 않은 펜스는 글 끝까지."""
        marks = [m.start() for m in _FENCE_MARK.finditer(text)]
        ranges = []
        for i in range(0, len(marks), 2):
            end = marks[i + 1] + 3 if i + 1 < len(marks) else len(text)
            ranges.append((marks[i], end))
        return ranges

    @staticmethod
    def _enclosing(bounds: list[int], start: int, end: int) -> tuple[int, int]:
        left = max(b for b in bounds if b <= start)
        right = min(b for b in bounds if b >= end)
        return left, right
