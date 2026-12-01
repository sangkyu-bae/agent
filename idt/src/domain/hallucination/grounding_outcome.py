"""직답 실행의 근거 판정 결과 — 실행 기록(step output_summary) 한 줄 요약.

Design Ref: direct-answer-grounding-policy §2.2·§3.
판정이 실제로 지운 문장 수를 남겨 판정 효용을 실측한다(DB 변경 없음).
reason(건너뜀 사유): off(호출자가 끔) | disabled(앱 설정·판정기 없음) |
no_sources(근거 없음) | judge_failed(판정기 실패, fail-open).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GroundingOutcome:
    judged: bool
    reason: str = ""
    high: int = 0
    stripped: int = 0

    @classmethod
    def skipped(cls, reason: str) -> GroundingOutcome:
        return cls(judged=False, reason=reason)

    def render(self) -> str:
        if not self.judged:
            return f"grounding=skipped reason={self.reason}"
        return f"grounding=judged high={self.high} stripped={self.stripped}"
