"""자동 추출 메모리 후보의 경로별 승인률을 집계한다 (조회 전용).

Design Ref: agent-run-memory-extraction §4.5 — 성장 로드맵 Phase 3 검증 목표
"자동 축적 메모리의 정밀도"를 일반 채팅과 에이전트 대화로 나눠 본다.

경로 구분: agent_memory.source_run_id → ai_run.agent_id
  - "general-chat" → 일반 채팅, 그 외 → 에이전트, ai_run 없음 → unknown(관측 실패)
승인률 = active / (active + rejected). 분모가 0 이면 "-".
수정 전 일반 채팅은 source_run_id 에 "RunId(value='<uuid>')" 를 저장했다 — 조인에서
UUID 만 꺼내 함께 집계한다(14번째 글자부터 36자).
두 테이블의 문자열 정렬 규칙이 달라(agent_memory 0900_ai_ci, ai_run unicode_ci)
조인 조건에 정렬 규칙을 명시한다.

집계 밖:
  - source_run_id 가 없는 행(수동 등록, 부정 평가 이유 기반 추출)
  - 사용자가 지운 후보(행이 지워져 남지 않음)

실행 (idt/ 에서):
    python -m scripts.memory_extraction_precision
    python -m scripts.memory_extraction_precision --days 7 --json

읽기 전용이다(SELECT 만). 메모리 내용은 출력하지 않는다.
"""
import argparse
import asyncio
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

from sqlalchemy import text
from src.infrastructure.persistence.database import get_session_factory

GENERAL_CHAT_AGENT_ID = "general-chat"
PATH_ORDER = ("general-chat", "agent", "unknown")
STATUSES = ("pending", "active", "rejected", "expired")

_QUERY = text(
    """
    SELECT
      CASE
        WHEN r.id IS NULL THEN 'unknown'
        WHEN r.agent_id = :general THEN 'general-chat'
        ELSE 'agent'
      END AS path,
      m.status AS status,
      COUNT(*) AS cnt
    FROM agent_memory m
    LEFT JOIN ai_run r
      ON r.id = (
        CASE
          WHEN m.source_run_id LIKE 'RunId(value=%'
            THEN SUBSTRING(m.source_run_id, 14, 36)
          ELSE m.source_run_id
        END
      ) COLLATE utf8mb4_unicode_ci
    WHERE m.source_run_id IS NOT NULL
      AND m.created_at >= :since
    GROUP BY path, m.status
    """
)


@dataclass(frozen=True)
class PathSummary:
    path: str
    pending: int = 0
    active: int = 0
    rejected: int = 0
    expired: int = 0

    @property
    def total(self) -> int:
        return self.pending + self.active + self.rejected + self.expired

    @property
    def approval_rate(self) -> float | None:
        decided = self.active + self.rejected
        return self.active / decided if decided else None


def summarize(rows) -> list[PathSummary]:
    """(path, status, count) 행 → 경로별 요약 (순수 함수). 모르는 상태는 버린다."""
    counts: dict[str, dict[str, int]] = {
        p: dict.fromkeys(STATUSES, 0) for p in PATH_ORDER
    }
    for path, status, cnt in rows:
        if path in counts and status in STATUSES:
            counts[path][status] += int(cnt)
    return [PathSummary(path=p, **counts[p]) for p in PATH_ORDER]


def render(summaries: list[PathSummary], days: int) -> str:
    lines = [
        f"최근 {days}일 자동 추출 메모리 후보 (경로별)",
        "경로          대기  승인  거절  만료  승인률",
    ]
    for s in summaries:
        rate = "-" if s.approval_rate is None else f"{s.approval_rate:.0%}"
        lines.append(
            f"{s.path:<12} {s.pending:>5} {s.active:>5} {s.rejected:>5} "
            f"{s.expired:>5}  {rate:>5}"
        )
    # 콘솔(cp949)에서 깨지지 않게 이모지·특수 기호를 쓰지 않는다.
    lines.append(
        "* 사용자가 삭제한 후보와 수동 등록, 부정 평가 이유 기반 추출은 집계에 없음"
    )
    return "\n".join(lines)


async def _load_rows(days: int) -> list[tuple]:
    since = datetime.utcnow() - timedelta(days=days)
    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            _QUERY, {"general": GENERAL_CHAT_AGENT_ID, "since": since}
        )
        return [tuple(r) for r in result.all()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=30, help="집계 기간(일)")
    parser.add_argument("--json", action="store_true", help="JSON 으로 출력")
    args = parser.parse_args()

    summaries = summarize(asyncio.run(_load_rows(args.days)))
    if args.json:
        print(json.dumps(
            [
                {**asdict(s), "total": s.total, "approval_rate": s.approval_rate}
                for s in summaries
            ],
            ensure_ascii=False, indent=2,
        ))
    else:
        print(render(summaries, args.days))
    return 0


if __name__ == "__main__":
    sys.exit(main())
