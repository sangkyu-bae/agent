"""도구 후보 번호·묶음 — Design Ref: tool-recommendation-coverage §3.1.

셀렉터 프롬프트에 tool_id 대신 짧은 번호(t1, t2 …)를 보여주고, 후보를 서버별로
묶어 같은 서버 도구끼리의 관계를 모델이 보게 한다. 모델이 긴 MCP id 를 베끼다
``internal:get_financials`` 처럼 지어내면 화이트리스트에서 전부 버려졌다(기준선
③ 6/6). 번호는 한 요청 안에서만 쓰고 버린다 — 저장·캐시는 실제 id 로 한다.

전부 순수 함수다(I/O·LLM 없음).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from src.domain.tool_selection.schemas import ToolCandidate

INTERNAL_GROUP_KEY = "internal"
INTERNAL_GROUP_TITLE = "내부 도구"
UNNAMED_SERVER_TITLE = "MCP 도구 {n}"
ALIAS_PREFIX = "t"
_MCP_PREFIX = "mcp:"


@dataclass(frozen=True)
class CandidateGroup:
    """프롬프트 묶음 1개 — 내부 도구 전체 또는 MCP 서버 1개."""

    key: str
    title: str
    description: str
    members: tuple[tuple[str, ToolCandidate], ...]


@dataclass(frozen=True)
class AliasBook:
    """묶음 + 번호 → 실제 tool_id 해석."""

    groups: tuple[CandidateGroup, ...]

    def resolve(self, raw_ids: Iterable[object]) -> list[object]:
        """번호는 실제 tool_id 로, 그 밖의 값은 그대로 돌려준다.

        모르는 번호·지어낸 id 를 여기서 버리지 않는다 — 검증(화이트리스트)과
        dropped 기록은 기존 ``sanitize`` 가 한다. 모델이 실제 id 를 직접 쓴
        경우도 그대로 통과한다(하위호환).
        """
        table = {
            alias.lower(): cand.tool_id
            for group in self.groups
            for alias, cand in group.members
        }
        resolved: list[object] = []
        for raw in raw_ids:
            if isinstance(raw, str) and raw.strip().lower() in table:
                resolved.append(table[raw.strip().lower()])
            else:
                resolved.append(raw)
        return resolved


def group_key(tool_id: str) -> str:
    """``mcp:{server}:{tool}`` → ``mcp:{server}``, 그 밖은 내부 묶음."""
    if tool_id.startswith(_MCP_PREFIX) and tool_id.count(":") >= 2:
        return tool_id.rsplit(":", 1)[0]
    return INTERNAL_GROUP_KEY


def display_name(candidate: ToolCandidate) -> str:
    """프롬프트에 보일 도구 이름 — MCP 는 id 마지막 조각(서버 접두 없이)."""
    if group_key(candidate.tool_id) != INTERNAL_GROUP_KEY:
        return candidate.tool_id.rsplit(":", 1)[-1]
    return candidate.name


def build_alias_book(candidates: Sequence[ToolCandidate]) -> AliasBook:
    """후보 → 묶음·번호. 같은 후보 집합이면 결과가 같다(결정성).

    순서: 내부 도구 묶음 → 이름 있는 MCP 서버(이름순) → 이름 없는 서버(key 순).
    묶음 안은 후보 원순서, 번호는 렌더 순서대로 t1….
    """
    buckets: dict[str, list[ToolCandidate]] = {}
    seen: set[str] = set()
    for cand in candidates:
        if cand.tool_id in seen:
            continue
        seen.add(cand.tool_id)
        buckets.setdefault(group_key(cand.tool_id), []).append(cand)
    headers = _headers(buckets)
    groups: list[CandidateGroup] = []
    counter = 0
    for key, title, description in headers:
        members = []
        for cand in buckets[key]:
            counter += 1
            members.append((f"{ALIAS_PREFIX}{counter}", cand))
        groups.append(CandidateGroup(key, title, description, tuple(members)))
    return AliasBook(groups=tuple(groups))


def _headers(
    buckets: dict[str, list[ToolCandidate]],
) -> list[tuple[str, str, str]]:
    """(key, title, description) 를 정렬 순서대로."""
    headers: list[tuple[str, str, str]] = []
    if INTERNAL_GROUP_KEY in buckets:
        headers.append((INTERNAL_GROUP_KEY, INTERNAL_GROUP_TITLE, ""))
    named: list[tuple[str, str, str]] = []
    unnamed: list[str] = []
    for key, members in buckets.items():
        if key == INTERNAL_GROUP_KEY:
            continue
        first = members[0]
        if first.server_name:
            named.append((key, first.server_name, first.server_description or ""))
        else:
            unnamed.append(key)
    headers.extend(sorted(named, key=lambda h: (h[1], h[0])))
    for index, key in enumerate(sorted(unnamed), start=1):
        description = buckets[key][0].server_description or ""
        headers.append((key, UNNAMED_SERVER_TITLE.format(n=index), description))
    return headers
