"""셀렉터 프롬프트 — Design Ref: §4.4.

파싱은 관대하게, 검증은 엄격하게. 여기서는 프롬프트 조립만 하고
출력 검증(화이트리스트 대조)은 domain policies.sanitize가 담당한다.
"""
import re

from src.domain.tool_selection.aliasing import AliasBook, display_name
from src.domain.tool_selection.policies import effective_description

MAX_DESCRIPTION_CHARS = 200
"""후보 1건당 설명 길이 상한.

선별에 필요한 건 "이 도구가 무엇을 하는가"뿐이고 인자 스키마는 실제 호출 시점에
바인딩된 도구가 알려준다. 실측(Doc Convert MCP) 결과 MCP 설명은 ``Args:`` 블록을
포함한 여러 줄 docstring이라, 자르지 않으면 도구 4개만으로 프롬프트 2천 자를 넘는다.
tool-recommendation-coverage 시제품: 400자로 늘려도 재현율이 오르지 않고 입력만
+2.5k 토큰 늘었다.
"""

MAX_SERVER_DESCRIPTION_CHARS = 120
"""서버 묶음 머리말 설명 상한 (tool-recommendation-coverage §3.3).

서버 설명은 묶음의 성격만 알리면 충분하다.
"""

_SECTION_HEAD = re.compile(r"\n\s*(?:Args?|Arguments|Returns?|Raises|Example)s?\s*:",
                           re.I)
_WHITESPACE = re.compile(r"\s+")


def summarize_description(text: str, limit: int = MAX_DESCRIPTION_CHARS) -> str:
    """설명을 한 줄로 압축한다 — 도구 1건 = 1줄 형식을 지키기 위함.

    ``Args:``/``Returns:`` 같은 시그니처 블록을 잘라내고, 남은 앞부분을 공백
    정규화해 상한까지 줄인다.
    """
    head = _SECTION_HEAD.split(text or "", maxsplit=1)[0]
    flat = _WHITESPACE.sub(" ", head).strip()
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1].rstrip() + "…"


# tool-recommendation-coverage §3.3 — 번호만 출력, 조회 도구 동반은 일반 규칙
# (특정 서버·도구 이름을 넣지 않는다: "일반화가 이긴다").
SELECTOR_SYSTEM_PROMPT = """\
당신은 도구 선별기다. 사용자 요청을 수행하는 데 실제로 필요한 도구를 고른다.

규칙:
- 최대 {top_k}개까지 고른다.
- 요청을 끝까지 수행하는 데 필요한 도구를 빠뜨리지 않되, 관련 없는 도구는 고르지 않는다.
- 입력값(식별자·코드)을 다른 도구로 먼저 얻어야 하면 그 조회 도구도 함께 고른다.
- 도구는 서버별로 묶여 있다. 같은 묶음의 도구는 함께 쓰는 경우가 많다.
- 반드시 목록의 번호(t1, t2 …)만 출력한다. 번호를 새로 만들지 않는다.
- 설명·인사말 없이 JSON만 출력한다.

출력 형식:
{{"tool_ids": ["t3", "t7"]}}"""


def build_user_prompt(query: str, book: AliasBook) -> str:
    """질의 + 서버별 묶음 후보 목록(번호 표기)을 프롬프트로 조립한다.

    설명이 저신호(스텁·공백)인 도구는 effective_description이 이름 토큰과
    서버명으로 보강하고(§3.3), 반대로 너무 긴 설명은 summarize_description이
    한 줄로 압축한다. 실제 tool_id 는 넣지 않는다 — 모델이 베낄 대상이 없어야
    지어낸 id 가 나오지 않는다(tool-recommendation-coverage §1.3).
    """
    lines: list[str] = []
    for group in book.groups:
        header = f"[{group.title}]"
        if group.description:
            summary = summarize_description(
                group.description, MAX_SERVER_DESCRIPTION_CHARS
            )
            header = f"{header} {summary}"
        lines.append(header)
        lines.extend(
            f"- {alias} | {display_name(cand)} | "
            f"{summarize_description(effective_description(cand))}"
            for alias, cand in group.members
        )
    catalog = "\n".join(lines)
    return f"질의: {query}\n\n사용 가능한 도구:\n{catalog}"
