"""위저드 기존 에이전트 하위 추천 — 후보 정리·번호 되돌림·에코 재검증 규칙.

Design Ref: wizard-existing-subagent-recommend §3.1/§3.2.

요청 문장과 접근 가능한 기존 에이전트의 **이름·설명만** 비교해 하위 에이전트
후보를 고른다. LLM 호출은 infrastructure 매처가 하고, 이 모듈은 결정적
규칙만 둔다: 후보 정렬·상한, 요청 단위 번호(a1…) ↔ agent_id, 결과 상한,
클라이언트 에코의 재검증(이름·설명은 서버 값으로 다시 채운다).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from src.domain.agent_create_pipeline.roles import RoleSplitPolicy
from src.domain.agent_create_pipeline.stages import PipelineStop


@dataclass(frozen=True)
class SubAgentCandidateRef:
    """접근 가능한 기존 에이전트 — 매칭에 쓰는 필드만."""

    agent_id: str
    name: str
    description: str
    source_type: str  # owned | department | public


@dataclass(frozen=True)
class SubAgentSuggestion:
    agent_id: str
    name: str
    description: str
    source_type: str
    task: str  # 이 에이전트에 맡길 일 한 줄


@dataclass(frozen=True)
class SubAgentPick:
    """매처 원시 출력 — 번호 기준. 검증은 Policy.resolve 가 한다."""

    alias: str
    task: str


@dataclass(frozen=True)
class SubAgentMatchResult:
    """매처 포트 결과 — 실패는 예외가 아니라 degraded 로 표현한다."""

    picks: tuple[SubAgentPick, ...] = ()
    degraded: bool = False
    reason: str | None = None


@dataclass(frozen=True)
class ExistingSubAgentEcho:
    """위저드가 다시 보내는 확정 목록 1건 — 신뢰하지 않는다."""

    agent_id: str
    task: str


AliasBook = tuple[tuple[str, SubAgentCandidateRef], ...]

_SOURCE_ORDER = {"owned": 0, "department": 1, "public": 2}


class SubAgentMatchPolicy:
    MAX_SUGGESTIONS = 3  # = RoleSplitPolicy.MAX_ROLES (하위 합계 상한)
    MAX_PROMPT_CANDIDATES = 100
    DESCRIPTION_PREVIEW = 160
    MAX_TASK_CHARS = 200
    ALIAS_PREFIX = "a"

    @staticmethod
    def should_match(stop: PipelineStop | None, tools_confirmed: bool) -> bool:
        """첫 도구 추천 호출에서만 — 논스톱·확정 이후 재호출은 매칭하지 않는다."""
        return stop is PipelineStop.TOOLS and not tools_confirmed

    @classmethod
    def prepare_candidates(
        cls,
        candidates: Sequence[SubAgentCandidateRef],
        exclude_ids: frozenset[str] = frozenset(),
    ) -> tuple[SubAgentCandidateRef, ...]:
        """중복·제외 id 를 빼고 내 것 → 부서 공개 → 전체 공개 순으로 자른다."""
        seen: set[str] = set(exclude_ids)
        kept: list[SubAgentCandidateRef] = []
        for cand in candidates:
            if cand.agent_id in seen:
                continue
            seen.add(cand.agent_id)
            kept.append(cand)
        kept.sort(key=lambda c: _SOURCE_ORDER.get(c.source_type, len(_SOURCE_ORDER)))
        return tuple(kept[: cls.MAX_PROMPT_CANDIDATES])

    @classmethod
    def alias_book(cls, candidates: Sequence[SubAgentCandidateRef]) -> AliasBook:
        return tuple(
            (f"{cls.ALIAS_PREFIX}{i}", cand)
            for i, cand in enumerate(candidates, start=1)
        )

    @classmethod
    def resolve(
        cls, result: SubAgentMatchResult, book: AliasBook
    ) -> tuple[SubAgentSuggestion, ...]:
        """번호 → 후보. 후보 밖 번호·중복·빈 task 는 버리고 최대 3개."""
        if result.degraded:
            return ()
        table = {alias: cand for alias, cand in book}
        out: dict[str, SubAgentSuggestion] = {}
        for pick in result.picks:
            cand = table.get(pick.alias.strip().lower())
            task = cls._clean_task(pick.task)
            if cand is None or not task or cand.agent_id in out:
                continue
            out[cand.agent_id] = cls._suggestion(cand, task)
        return tuple(out.values())[: cls.MAX_SUGGESTIONS]

    @classmethod
    def confirm_echo(
        cls,
        echo: Sequence[ExistingSubAgentEcho],
        accessible: Sequence[SubAgentCandidateRef],
    ) -> tuple[SubAgentSuggestion, ...]:
        """접근 가능한 id 만 남기고 이름·설명은 서버 값으로 다시 채운다."""
        table = {c.agent_id: c for c in accessible}
        out: dict[str, SubAgentSuggestion] = {}
        for item in echo:
            cand = table.get(item.agent_id)
            if cand is None or cand.agent_id in out:
                continue
            task = cls._clean_task(item.task) or cls._clean_task(cand.description)
            out[cand.agent_id] = cls._suggestion(cand, task)
        return tuple(out.values())[: cls.MAX_SUGGESTIONS]

    @staticmethod
    def role_budget(existing_count: int) -> int:
        """새 담당으로 만들 수 있는 수 — 기존 에이전트와 합쳐 최대 3개."""
        return max(0, RoleSplitPolicy.MAX_ROLES - existing_count)

    @classmethod
    def _clean_task(cls, task: str) -> str:
        return (task or "").strip()[: cls.MAX_TASK_CHARS]

    @staticmethod
    def _suggestion(cand: SubAgentCandidateRef, task: str) -> SubAgentSuggestion:
        return SubAgentSuggestion(
            agent_id=cand.agent_id,
            name=cand.name,
            description=cand.description,
            source_type=cand.source_type,
            task=task,
        )
