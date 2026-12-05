"""EvidenceBudgetPolicy: 생성기 근거 블록의 압축·할당·절단 규칙.

Design Ref: document-generator-evidence-budget §3 (R1~R6).

문서생성기·엑셀 생성·표 계산·발표자료 노드가 받는 근거는 상류 워커 출력을
이어 붙인 블록이다. 기존에는 앞에서부터 상한까지만 써서 뒤에 수집된 워커가
통째로 사라졌다. 이 정책은 워커별로 공정하게 상한을 나눈다.

- R1 본문 전체가 JSON 이면 공백 없이 다시 직렬화한다(값 보존, 숫자 표기만 정규화).
- R2 상한 이하면 자르지 않는다. 비JSON 이면 기존 형식과 바이트 동일.
- R3 짧은 워커부터 균등 몫을 채우고 남는 몫은 큰 워커에 다시 나눈다.
- R4 잘리는 워커는 앞·뒤를 함께 남기고 가운데에 생략 표시를 넣는다.
- R5 몫이 생략 표시보다 작으면 본문 없이 머리말만 남긴다(Act-1). 머리말·구분자
  합계가 상한을 넘는 극단값만 생성기 안전망(_truncate)이 마지막으로 자른다.

domain 순수 모듈 — LangChain 메시지를 모르고 문자열만 다룬다.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass

_JSON_OPENERS = ("{", "[")


@dataclass(frozen=True)
class EvidenceItem:
    """워커 하나의 근거. name 은 머리말 [name] 이 된다."""

    name: str
    body: str


@dataclass(frozen=True)
class EvidenceItemStat:
    name: str
    original_chars: int
    compacted_chars: int
    kept_chars: int
    truncated: bool


@dataclass(frozen=True)
class EvidenceBudgetResult:
    text: str
    stats: tuple[EvidenceItemStat, ...]
    truncated: bool

    @property
    def original_chars(self) -> int:
        """압축 전 본문 합계(머리말·구분자 제외)."""
        return sum(s.original_chars for s in self.stats)

    @property
    def compacted_chars(self) -> int:
        """압축 후 본문 합계(머리말·구분자 제외)."""
        return sum(s.compacted_chars for s in self.stats)

    @property
    def kept_body_chars(self) -> int:
        """블록에 실린 본문 합계(머리말·구분자 제외, 생략 표시 포함)."""
        return sum(s.kept_chars for s in self.stats)


@dataclass(frozen=True)
class EvidenceBudgetPolicy:
    max_chars: int = 20000
    head_ratio: float = 0.6

    HEADER_FORMAT = "[{name}]\n"
    SEPARATOR = "\n\n---\n\n"
    OMISSION_FORMAT = "\n…(중간 {n:,}자 생략)…\n"

    def __post_init__(self) -> None:
        if self.max_chars < 1:
            raise ValueError(f"max_chars must be >= 1: {self.max_chars}")
        if not 0.0 < self.head_ratio < 1.0:
            raise ValueError(f"head_ratio must be within (0, 1): {self.head_ratio}")

    def render(self, items: Sequence[EvidenceItem]) -> EvidenceBudgetResult:
        if not items:
            return EvidenceBudgetResult(text="", stats=(), truncated=False)
        headers = [self.HEADER_FORMAT.format(name=i.name) for i in items]
        bodies = [_compact(i.body) for i in items]
        sizes = [len(h) + len(b) for h, b in zip(headers, bodies)]
        overhead = len(self.SEPARATOR) * (len(items) - 1)
        if sum(sizes) + overhead <= self.max_chars:
            kept = bodies
        else:
            allocs = _allocate(sizes, self.max_chars - overhead)
            kept = [
                self._cut(body, alloc - len(header))
                for body, header, alloc in zip(bodies, headers, allocs)
            ]
        text = self.SEPARATOR.join(h + k for h, k in zip(headers, kept))
        stats = tuple(
            EvidenceItemStat(
                name=item.name,
                original_chars=len(item.body),
                compacted_chars=len(body),
                kept_chars=len(k),
                truncated=k != body,
            )
            for item, body, k in zip(items, bodies, kept)
        )
        return EvidenceBudgetResult(
            text=text, stats=stats, truncated=any(s.truncated for s in stats)
        )

    def _cut(self, body: str, keep: int) -> str:
        """R4/R5 — 본문을 keep 글자 이내로, 앞·뒤를 남기며 자른다."""
        # Act-1 G-3: 몫이 음수여도 빈 본문은 그대로(잘린 것이 아님)
        if len(body) <= max(keep, 0):
            return body
        marker, room = self._fit_marker(len(body), keep)
        if keep < len(marker):
            # Act-1 G-2: 표시조차 못 넣는 몫이면 머리말만 남겨 상한을 지킨다
            return ""
        head = int(room * self.head_ratio)
        tail = room - head
        return body[:head] + marker + (body[-tail:] if tail else "")

    def _fit_marker(self, body_len: int, keep: int) -> tuple[str, int]:
        """표시 문구의 숫자 = 실제 생략 글자 수가 되도록 맞춘다(자릿수 변화 고정점)."""
        room = 0
        marker = self.OMISSION_FORMAT.format(n=body_len)
        for _ in range(3):
            room = max(keep - len(marker), 0)
            updated = self.OMISSION_FORMAT.format(n=body_len - room)
            if updated == marker:
                break
            marker = updated
        return marker, room


def _compact(body: str) -> str:
    """R1 — 본문 전체가 JSON 이면 공백 없이 다시 직렬화, 아니면 원문."""
    stripped = body.strip()
    if not stripped.startswith(_JSON_OPENERS):
        return body
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return body
    return json.dumps(parsed, ensure_ascii=False, separators=(",", ":"))


def _allocate(sizes: list[int], available: int) -> list[int]:
    """R3 — 짧은 블록부터 균등 몫을 채우고 남은 몫을 큰 블록에 다시 나눈다."""
    allocs = [0] * len(sizes)
    order = sorted(range(len(sizes)), key=lambda i: sizes[i])
    remaining = max(available, 0)
    for position, index in enumerate(order):
        left = len(order) - position
        share = remaining // left
        if sizes[index] > share:
            for rest in order[position:]:
                allocs[rest] = share
            return allocs
        allocs[index] = sizes[index]
        remaining -= sizes[index]
    return allocs
