"""위저드 역할 분담 — 분할 판단·계획 검증·이름·부모 지침 부록 규칙.

Design Ref: wizard-role-subagents §3.1/§3.2 (D1~D10).

담당을 나눠 달라는 요청을 서브에이전트(하위 에이전트) 계획으로 바꿀 때의
결정적 규칙만 둔다. LLM 계획 호출은 infrastructure 어댑터가 하고, 이 모듈은
그 결과를 확정 도구 기준으로 검증·정리한다(클라이언트 에코값도 같은 검증).

도구 id 는 파이프라인 카탈로그 표기 — `internal:{id}`, `mcp:{server}:{tool}`.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from src.domain.agent_create_pipeline.policies import KNOWLEDGE_TOOL_ID


class RoleSplitMode(StrEnum):
    EXPLICIT = "explicit"  # 사용자가 담당 분담을 명시
    SUGGESTED = "suggested"  # 기준 충족 — 제안만
    SKIP = "skip"


@dataclass(frozen=True)
class RoleDraft:
    name: str
    description: str
    tool_ids: tuple[str, ...]
    instruction: str


@dataclass(frozen=True)
class RolePlannerResult:
    """역할 계획 포트 결과 — 실패는 예외가 아니라 degraded 로 표현한다."""

    drafts: tuple[RoleDraft, ...] = ()
    degraded: bool = False
    reason: str | None = None


@dataclass(frozen=True)
class RolePlan:
    mode: RoleSplitMode
    roles: tuple[RoleDraft, ...]
    parent_tool_ids: tuple[str, ...]
    note: str = ""
    # wizard-tool-dependencies §3.1 (Plan FR-09): parent_tool_ids 중 결과물·
    # 부모 고정 도구가 아닌 것 — 담당에 배정되지 않아 이 에이전트가 직접 쓴다.
    direct_tool_ids: tuple[str, ...] = ()


# D1 — 분담 대상어와 나누기 동사가 함께 있어야 명시로 본다(오탐 방지).
_ROLE_WORDS = re.compile(r"담당|역할|분담|서브\s*에이전트|하위\s*에이전트")
_SPLIT_WORDS = re.compile(r"나누|나눠|나눔|분담|맡기|맡겨")
# D4 — 결과물 도구와 빌트인(위키)은 항상 부모에 남긴다.
_OUTPUT_TOOL_IDS = frozenset(
    {
        "internal:document_generator",
        "internal:document_extractor",
        "internal:excel_export",
        "internal:presentation_generator",
        "internal:image_generate",
        # Check G-1: 문서 검색 도구의 KB 설정(tool_configs)은 에이전트별이고 위저드
        # KB 는 부모에만 붙는다 — 하위로 보내면 KB 없는 검색 도구가 된다.
        KNOWLEDGE_TOOL_ID,
    }
)
_BUILTIN_PREFIX = "internal:wiki_"


class RoleSplitPolicy:
    MAX_ROLES = 3  # = AgentBuilderPolicy.MAX_SUB_AGENTS
    SUGGEST_MIN_TOOLS = 3
    SUGGEST_MIN_SOURCES = 2
    MAX_NAME_CHARS = 40
    MAX_DESCRIPTION_CHARS = 500
    MAX_INSTRUCTION_CHARS = 4000
    MAX_TOOLS_PER_ROLE = 10  # = RoleIn·NewSubAgentRequest tool_ids max_length
    MAX_AGENT_NAME_CHARS = 200
    APPENDIX_TITLE = "## 담당 위임"
    APPENDIX_FOOTER = "각 담당의 결과를 모아 최종 결과물을 만든다."
    NAME_SEPARATOR = " · "

    # ── D1~D3 분할 판단 ────────────────────────────────────────────
    @classmethod
    def decide(
        cls,
        user_request: str,
        tool_ids: Sequence[str],
        parent_only: frozenset[str] = frozenset(),
    ) -> RoleSplitMode:
        text = user_request or ""
        if _ROLE_WORDS.search(text) and _SPLIT_WORDS.search(text):
            return RoleSplitMode.EXPLICIT
        assignable = cls.assignable_tools(tool_ids, parent_only)
        sources = {cls.source_of(t) for t in assignable}
        if (
            len(assignable) >= cls.SUGGEST_MIN_TOOLS
            and len(sources) >= cls.SUGGEST_MIN_SOURCES
        ):
            return RoleSplitMode.SUGGESTED
        return RoleSplitMode.SKIP

    @staticmethod
    def is_parent_only(
        tool_id: str, parent_only: frozenset[str] = frozenset()
    ) -> bool:
        """D4 + wizard-tool-dependencies §3.1 (Plan FR-08).

        parent_only 는 호출부가 데이터(카탈로그 category=="action")로 고른
        결과물·변환 도구다 — 도구명을 여기에 더 하드코딩하지 않는다.
        """
        return (
            tool_id in _OUTPUT_TOOL_IDS
            or tool_id.startswith(_BUILTIN_PREFIX)
            or tool_id in parent_only
        )

    @classmethod
    def assignable_tools(
        cls, tool_ids: Sequence[str], parent_only: frozenset[str] = frozenset()
    ) -> tuple[str, ...]:
        return tuple(t for t in tool_ids if not cls.is_parent_only(t, parent_only))

    @staticmethod
    def source_of(tool_id: str) -> str:
        """출처 — MCP 는 서버 id, 내부 도구는 'internal' 하나."""
        if tool_id.startswith("mcp:"):
            return tool_id.split(":", 2)[1]
        if tool_id.startswith("internal:"):
            return "internal"
        return tool_id

    # ── D5~D7 계획 검증 ────────────────────────────────────────────
    @classmethod
    def validate(
        cls,
        mode: RoleSplitMode,
        drafts: Sequence[RoleDraft],
        confirmed: Sequence[str],
        parent_only: frozenset[str] = frozenset(),
        max_roles: int = MAX_ROLES,
    ) -> RolePlan | None:
        """확정 도구 기준으로 계획을 정리한다. 담당이 2개 미만이면 None(D6).

        max_roles — wizard-existing-subagent-recommend FR-07: 기존 에이전트를
        하위로 붙이면 새 담당 몫이 그만큼 줄어든다(합계 MAX_ROLES).
        """
        assignable = cls.assignable_tools(confirmed, parent_only)
        roles = cls._clean_roles(drafts, assignable)
        note = ""
        if len(roles) > max_roles:
            note = cls._overflow_note(len(roles), max_roles)
            roles = roles[:max_roles]
        if len(roles) < 2:
            return None
        assigned = {t for r in roles for t in r.tool_ids}
        parent = tuple(t for t in confirmed if t not in assigned)
        direct = tuple(t for t in assignable if t not in assigned)
        return RolePlan(
            mode=mode,
            roles=tuple(roles),
            parent_tool_ids=parent,
            note=note,
            direct_tool_ids=direct,
        )

    @classmethod
    def _overflow_note(cls, requested: int, max_roles: int) -> str:
        existing = cls.MAX_ROLES - max_roles
        if existing > 0:
            return (
                f"기존 에이전트 {existing}개를 포함해 하위 에이전트는 최대 "
                f"{cls.MAX_ROLES}개입니다 — 새 담당은 {max_roles}개만 만듭니다. "
                "나머지 도구는 이 에이전트가 직접 씁니다."
            )
        return (
            f"요청한 담당 {requested}개 중 {cls.MAX_ROLES}개로 합쳤습니다 — "
            f"서브에이전트는 최대 {cls.MAX_ROLES}개입니다. "
            "나머지 도구는 이 에이전트가 직접 씁니다."
        )

    @classmethod
    def _clean_roles(
        cls,
        drafts: Sequence[RoleDraft],
        assignable: tuple[str, ...],
    ) -> list[RoleDraft]:
        allowed = set(assignable)
        used: set[str] = set()
        roles: list[RoleDraft] = []
        for draft in drafts:
            # Check G-6: 담당별 도구는 RoleIn·NewSubAgentRequest 상한(10)까지만 —
            # 넘친 도구는 배정되지 않아 부모 도구로 남는다.
            tools = tuple(
                dict.fromkeys(
                    t for t in draft.tool_ids if t in allowed and t not in used
                )
            )[: cls.MAX_TOOLS_PER_ROLE]
            if not tools or not draft.instruction.strip() or not draft.name.strip():
                continue
            used.update(tools)
            roles.append(cls._clamp(replace(draft, tool_ids=tools)))
        return roles

    @classmethod
    def _clamp(cls, draft: RoleDraft) -> RoleDraft:
        return replace(
            draft,
            name=draft.name.strip()[: cls.MAX_NAME_CHARS],
            description=draft.description.strip()[: cls.MAX_DESCRIPTION_CHARS],
            instruction=draft.instruction.strip()[: cls.MAX_INSTRUCTION_CHARS],
        )

    # ── D8·D9 이름·부록 ────────────────────────────────────────────
    @classmethod
    def child_name(cls, parent_name: str, role_name: str) -> str:
        name = f"{parent_name.strip()}{cls.NAME_SEPARATOR}{role_name.strip()}"
        return name[: cls.MAX_AGENT_NAME_CHARS]

    @classmethod
    def render_parent_appendix(
        cls,
        plan: RolePlan | None,
        existing: Sequence[tuple[str, str]] = (),
    ) -> str:
        """부모 지침 `## 담당 위임` 부록. 새 담당 다음에 기존 에이전트(이름, 맡길 일).

        wizard-existing-subagent-recommend FR-09: 계획 없이 기존 에이전트만
        있어도 부록을 만든다. 둘 다 없으면 빈 문자열.
        """
        items = [(r.name, r.description) for r in plan.roles] if plan else []
        items += list(existing)
        if not items:
            return ""
        lines = [cls.APPENDIX_TITLE]
        lines += [f"- {name}: {text}" for name, text in items]
        lines.append(cls.APPENDIX_FOOTER)
        return "\n".join(lines)
