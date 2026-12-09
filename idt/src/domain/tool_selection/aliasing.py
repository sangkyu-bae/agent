"""도구 후보 번호·묶음 — Design Ref: tool-recommendation-coverage §3.1.

셀렉터 프롬프트에 tool_id 대신 짧은 번호(t1, t2 …)를 보여주고, 후보를 서버별로
묶어 같은 서버 도구끼리의 관계를 모델이 보게 한다. 모델이 긴 MCP id 를 베끼다
``internal:get_financials`` 처럼 지어내면 화이트리스트에서 전부 버려졌다(기준선
③ 6/6). 번호는 한 요청 안에서만 쓰고 버린다 — 저장·캐시는 실제 id 로 한다.

전부 순수 함수다(I/O·LLM 없음).
"""

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from src.domain.tool_selection.schemas import ToolCandidate

INTERNAL_GROUP_KEY = "internal"
INTERNAL_GROUP_TITLE = "내부 도구"
UNNAMED_SERVER_TITLE = "MCP 도구 {n}"
ALIAS_PREFIX = "t"
_MCP_PREFIX = "mcp:"
_SERVER_LEVEL_PREFIX = "mcp_"


@dataclass(frozen=True)
class ResolveOutcome:
    """해석 결과 — wizard-tool-dependencies Design §3.1.

    ids 는 입력과 같은 길이·순서다. 검증(후보 밖 id 버림)은 호출부가 한다.
    name_fixed 는 이름 유일 보정이 일어난 (원문, 보정 id) — 관측 로그용.
    """

    ids: list[object]
    name_fixed: tuple[tuple[str, str], ...]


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

    def label(self, tool_id: str) -> str | None:
        """후보면 ``[t3] 이름`` — 프롬프트의 현재 도구·힌트 표기용. 아니면 None."""
        for group in self.groups:
            for alias, cand in group.members:
                if cand.tool_id == tool_id:
                    return f"[{alias}] {display_name(cand)}"
        return None

    def resolve_one(self, raw: object) -> object:
        """단일 필드(workers[].tool_id 등)용 — resolve_with_name_fallback 1건."""
        return self.resolve_with_name_fallback([raw]).ids[0]

    def resolve_with_name_fallback(self, raw_ids: Iterable[object]) -> ResolveOutcome:
        """Design Ref: wizard-tool-dependencies §3.1 (Plan FR-02).

        ① 번호(대소문자·대괄호 무시) ② 후보 id 그대로 ③ 원래 id 형태에서 마지막
        조각을 도구 이름으로 보고, 그 이름의 후보가 **하나뿐**이면 그 id
        ④ 그 밖은 원문 그대로(호출부 sanitize 가 버리고 관측한다).
        LLM 이 MCP 서버 UUID 를 다른 서버 것으로 옮겨 적는 오류(진단 3/3)를 ③이
        구한다. 이름이 둘 이상 서버에 있으면 고르지 않는다(Plan SC-8).
        """
        aliases, ids, by_name = self._tables()
        resolved: list[object] = []
        fixed: list[tuple[str, str]] = []
        for raw in raw_ids:
            if not isinstance(raw, str):
                resolved.append(raw)
                continue
            key = raw.strip().strip("[]").strip()
            if key.lower() in aliases:
                resolved.append(aliases[key.lower()])
            elif key in ids:
                resolved.append(key)
            elif len(by_name.get(_tool_name(key), ())) == 1:
                target = by_name[_tool_name(key)][0]
                resolved.append(target)
                fixed.append((raw, target))
            else:
                resolved.append(raw)
        return ResolveOutcome(ids=resolved, name_fixed=tuple(fixed))

    def names_by_alias(self) -> dict[str, str]:
        """번호(소문자) → 프롬프트에 보인 도구 이름."""
        return {
            alias.lower(): display_name(cand)
            for group in self.groups
            for alias, cand in group.members
        }

    def _tables(self) -> tuple[dict[str, str], set[str], dict[str, list[str]]]:
        aliases: dict[str, str] = {}
        by_name: dict[str, list[str]] = {}
        for group in self.groups:
            for alias, cand in group.members:
                aliases[alias.lower()] = cand.tool_id
                by_name.setdefault(_tool_name(cand.tool_id), []).append(cand.tool_id)
        return aliases, set(aliases.values()), by_name


def _tool_name(tool_id: str) -> str:
    """``mcp:{x}:{name}`` / ``internal:{name}`` / ``{name}`` → ``name``."""
    return tool_id.rsplit(":", 1)[-1].strip()


def render_alias_lines(
    book: AliasBook,
    *,
    describe: Callable[[ToolCandidate], str],
    header_description: Callable[[str], str] = lambda text: text,
    extra: Callable[[ToolCandidate], str | None] | None = None,
) -> str:
    """묶음별 ``[서버] 설명`` 머리말 + ``- [t3] 이름 — 설명`` 라인.

    Design Ref: wizard-tool-dependencies §2.1 — composer·planner·역할 계획기·
    프롬프트 생성기가 같은 표기를 쓴다. 실제 tool_id 는 넣지 않는다.
    extra 가 문자열을 주면 다음 줄에 들여 써서 붙인다(예: 입력 인자 요약).
    """
    lines: list[str] = []
    for group in book.groups:
        summary = header_description(group.description) if group.description else ""
        lines.append(f"[{group.title}] {summary}".rstrip())
        for alias, cand in group.members:
            text = describe(cand)
            line = f"- [{alias}] {display_name(cand)}"
            lines.append(f"{line} — {text}" if text else line)
            note = extra(cand) if extra else None
            if note:
                lines.append(f"  {note}")
    return "\n".join(lines)


def group_key(tool_id: str) -> str:
    """``mcp:{server}:{tool}`` → ``mcp:{server}``, 그 밖은 내부 묶음."""
    if tool_id.startswith(_MCP_PREFIX) and tool_id.count(":") >= 2:
        return tool_id.rsplit(":", 1)[0]
    # composer 의 서버 단위 폴백 후보(``mcp_{server}``)는 그 서버 묶음에 넣는다.
    if tool_id.startswith(_SERVER_LEVEL_PREFIX):
        return f"{_MCP_PREFIX}{tool_id[len(_SERVER_LEVEL_PREFIX):]}"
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


# ── 자유 문장 속 번호 → 도구 이름 ─────────────────────────────────────────
# wizard-tool-dependencies module-5 실측: 역할 지침에 "현재가는 t6 도구를 사용하여"
# 처럼 번호가 그대로 남았다. 번호는 한 프롬프트 안에서만 의미가 있으므로 출력
# 문장(지침·시스템 프롬프트·프롬프트 섹션)에서는 도구 이름으로 바꾼다.
# 앞뒤가 영숫자·밑줄이면 번호로 보지 않는다(at2, t2x, t1000 의 일부 등).
_ALIAS_TOKEN = re.compile(
    rf"(?<![0-9A-Za-z_])\[?({ALIAS_PREFIX}\d+)\]?(?![0-9A-Za-z_])", re.IGNORECASE
)


def rename_aliases_in_text(book: AliasBook, text: str) -> str:
    """``t3`` / ``[t3]`` → 도구 이름. 바로 뒤에 같은 이름이 붙어 있으면
    (``[t3] get_quote``, ``t3(get_quote)``) 한 번만 남긴다. 모르는 번호는 그대로."""
    if not text:
        return text
    names = book.names_by_alias()
    out: list[str] = []
    pos = 0
    for match in _ALIAS_TOKEN.finditer(text):
        name = names.get(match.group(1).lower())
        if name is None or match.start() < pos:
            continue
        out.append(text[pos:match.start()])
        out.append(name)
        pos = match.end()
        dup = re.match(
            rf"\s*[(（]\s*{re.escape(name)}\s*[)）]|\s+{re.escape(name)}(?![0-9A-Za-z_])",
            text[pos:],
        )
        if dup:
            pos += dup.end()
    out.append(text[pos:])
    return "".join(out)


def rename_aliases_in(book: AliasBook, obj: Any) -> Any:
    """구조화 출력(pydantic 모델·list·dict)의 모든 문자열 필드에 제자리 적용.

    도메인은 pydantic 에 기대지 않는다 — ``model_fields`` 를 가진 객체만 걷는다.
    tool_id 처럼 이미 실제 id 로 해석된 값은 번호 꼴이 아니라 바뀌지 않는다.
    """
    if isinstance(obj, str):
        return rename_aliases_in_text(book, obj)
    if isinstance(obj, list):
        for i, item in enumerate(obj):
            obj[i] = rename_aliases_in(book, item)
        return obj
    if isinstance(obj, tuple):
        return tuple(rename_aliases_in(book, item) for item in obj)
    if isinstance(obj, dict):
        for key in list(obj):
            obj[key] = rename_aliases_in(book, obj[key])
        return obj
    fields = getattr(type(obj), "model_fields", None)
    if fields:
        for field in fields:
            value = getattr(obj, field)
            new = rename_aliases_in(book, value)
            if new is not value:
                setattr(obj, field, new)
    return obj
