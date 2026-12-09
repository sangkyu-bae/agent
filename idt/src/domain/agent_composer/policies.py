"""ComposePolicy: 초안 보정·판정 도메인 규칙.

LLM 출력을 신뢰하지 않고 서버가 최종 결정한다(nl-agent-composer D7).
상한값(max_tools 등)은 호출부가 AgentBuilderPolicy 상수를 넘겨 단일 출처를 유지한다.
"""
import re

_INTERNAL_PREFIX = "internal:"
# wizard-tool-dependencies §3.1 (Plan FR-06) — Fix 탭 요청의 도구 제거 의도.
_REMOVAL_INTENT = re.compile(r"빼|제거|삭제|없애|지워|remove|delete", re.IGNORECASE)


class ComposePolicy:
    # fix-agent-composer: Fix 채팅 history 절단 상한
    MAX_HISTORY_TURNS = 6
    MAX_HISTORY_TURN_CHARS = 500

    @staticmethod
    def clamp_history(turns: list) -> list[dict]:
        """최근 MAX_HISTORY_TURNS턴만 유지하고 턴당 content를 절단한다.

        입력은 role/content 속성을 가진 객체 목록(duck-typed),
        출력은 LLM messages 호환 {role, content} dict 목록.
        """
        recent = turns[-ComposePolicy.MAX_HISTORY_TURNS:]
        return [
            {
                "role": t.role,
                "content": t.content[: ComposePolicy.MAX_HISTORY_TURN_CHARS],
            }
            for t in recent
        ]

    # ── 내부 도구 표기 정규화 (builder-doc-type-guard Design §2.1) ──────────
    # 폼·현재 설정은 카탈로그 표기(`internal:x`)이고 후보는 접두사 없는 `x`다.
    # LLM 이 현재 설정 표기를 그대로 돌려주면 drop_unknown_tools 가 지웠다(H1).

    @staticmethod
    def to_candidate_tool_id(tool_id: str) -> str:
        """카탈로그 표기 내부 도구를 후보 표기로. MCP·접두사 없는 id 는 그대로."""
        if tool_id.startswith(_INTERNAL_PREFIX):
            return tool_id[len(_INTERNAL_PREFIX):]
        return tool_id

    @staticmethod
    def normalize_internal_ids(workers: list, candidate_ids: set[str]) -> bool:
        """`internal:x` 워커 중 x 가 후보에 있는 것만 x 로 바꾼다 (제자리 수정).

        후보에 없는 내부 도구는 그대로 두어 drop_unknown_tools 가 제외한다.
        반환: 바꾼 워커가 있는지.
        """
        changed = False
        for w in workers:
            if w.tool_id in candidate_ids:
                continue
            mapped = ComposePolicy.to_candidate_tool_id(w.tool_id)
            if mapped != w.tool_id and mapped in candidate_ids:
                w.tool_id = mapped
                changed = True
        return changed

    # ── Fix 탭 도구 유실 보정 (wizard-tool-dependencies Design §2.2) ────────
    # 실측: "프롬프트만 간결하게" 요청에도 LLM 이 기존 도구를 workers 에서 빠뜨려
    # 말없이 해제됐다. 제거를 요청하지 않았으면 되살리고 알린다.

    @staticmethod
    def has_removal_intent(text: str) -> bool:
        return bool(_REMOVAL_INTENT.search(text or ""))

    @staticmethod
    def find_lost_tools(
        current_ids: list[str], worker_ids: list[str]
    ) -> list[str]:
        """현재 설정에 있었는데 초안 워커에 없는 도구.

        후보 표기로 바꾸고, 순서는 유지하며 중복은 뺀다.
        """
        present = {ComposePolicy.to_candidate_tool_id(t) for t in worker_ids}
        lost: list[str] = []
        for raw in current_ids:
            tool_id = ComposePolicy.to_candidate_tool_id(raw)
            if tool_id not in present and tool_id not in lost:
                lost.append(tool_id)
        return lost

    @staticmethod
    def drop_unknown_tools(
        workers: list, candidate_ids: set[str]
    ) -> tuple[list, list[str]]:
        """후보에 없는 tool_id 워커 제거. (유지 워커, drop된 tool_id) 반환."""
        kept = [w for w in workers if w.tool_id in candidate_ids]
        dropped = [w.tool_id for w in workers if w.tool_id not in candidate_ids]
        return kept, dropped

    @staticmethod
    def clamp_tool_count(
        workers: list, max_tools: int
    ) -> tuple[list, list[str]]:
        """sort_order 오름차순 상위 max_tools 유지. (유지 워커, 잘린 tool_id) 반환."""
        ordered = sorted(workers, key=lambda w: w.sort_order)
        kept = ordered[:max_tools]
        cut = [w.tool_id for w in ordered[max_tools:]]
        return kept, cut

    @staticmethod
    def clamp_system_prompt(prompt: str, max_length: int) -> tuple[str, bool]:
        """max_length 초과 시 절단. (프롬프트, 절단 여부) 반환."""
        if len(prompt) <= max_length:
            return prompt, False
        return prompt[:max_length], True

    @staticmethod
    def derive_coverage(worker_count: int, missing: list) -> str:
        """서버 재산정: 워커 0 → none / missing 있음 → partial / 그 외 full."""
        if worker_count == 0:
            return "none"
        if missing:
            return "partial"
        return "full"


class PlannerPolicy:
    """Planner HITL 질문 판정 규칙 (fix-agent-planner-hitl).

    클라이언트가 신고하는 라운드 값은 신뢰하지 않고 서버가 clamp한다.
    """

    CONFIDENCE_THRESHOLD: float = 0.8
    MAX_CLARIFICATION_ROUNDS: int = 2
    MAX_QUESTIONS_PER_ROUND: int = 3

    @classmethod
    def clamp_round(cls, round_: int) -> int:
        """클라이언트 신고 라운드를 0..MAX 범위로 clamp (음수·과대값 방어)."""
        return max(0, min(round_, cls.MAX_CLARIFICATION_ROUNDS))

    @classmethod
    def should_ask(cls, confidence: float, question_count: int, round_: int) -> bool:
        """질문 있음 AND confidence < 임계값 AND 라운드 여유 → 질문 반환."""
        return (
            question_count > 0
            and confidence < cls.CONFIDENCE_THRESHOLD
            and round_ < cls.MAX_CLARIFICATION_ROUNDS
        )

    @classmethod
    def clamp_questions(cls, questions: list) -> list:
        """상위 MAX_QUESTIONS_PER_ROUND개만 유지."""
        return questions[: cls.MAX_QUESTIONS_PER_ROUND]
