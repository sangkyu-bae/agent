"""FeedbackWikiDistiller — 부정 평가(Q/A+이유)에서 팀 지식 초안 판정·정제 (wiki-feedback-loop §3-3).

WikiDistiller 동형: LLM 주입(테스트 mock), 운영은 from_openai 팩토리.
판정+정제를 LLM 1회로 통합 — worthy=false·파싱 실패·빈 필드는 None(강제 생성 금지).
"""
import json

from langchain_core.messages import HumanMessage, SystemMessage

from src.application.wiki.interfaces import FeedbackWikiDistillerInterface
from src.application.wiki.schemas import FeedbackWikiDraft
from src.domain.llm.interfaces import UtilityLLMProviderPort
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.wiki.policies import WikiPolicy

_SYSTEM_PROMPT = (
    "당신은 사용자 피드백에서 '팀 전체에 유효한 일반 지식'만 골라내는 심사자입니다.\n"
    "사용자가 AI 답변에 '싫어요'를 누르고 이유를 남겼습니다.\n"
    "다음에 해당하는 지식만 승격 대상입니다:\n"
    "- 용어의 정의·교정\n"
    "- 사실/수치의 교정 (이유에 근거가 있는 경우만)\n"
    "- 정책·규정·절차 지식\n"
    "규칙:\n"
    "- 개인 선호·일회성 불만·형식 불평은 승격 금지\n"
    "- 이유에 없는 원인이나 사실을 추측하지 마세요\n"
    "- 승격 가치가 없으면 {\"worthy\": false} 만 출력\n"
    "- 있으면 다음 JSON만 출력 (설명 금지):\n"
    '{"worthy": true, "title": "간결한 제목", "content": "위키 본문(사실 중심)", '
    '"confidence": 0~100, "match_id": "같은 주제인 기존 초안 후보 id 또는 null"}\n'
    # Design Ref: feedback-wiki-reinforce-match §2.1 — 출력 형식에 match_id 가 없어
    # 모델이 사용자 메시지의 병합 지시를 무시했다(진단 0/6 → 형식 추가 6/6).
    "- 기존 초안 후보가 주어지지 않았거나 같은 주제가 확실하지 않으면 match_id는 null"
)
_NO_MATCH = {"", "null", "none"}  # 모델이 문자열로 낸 '매칭 없음' — 로그 대상 아님
_TITLE_MAX = 200
_DEFAULT_CONFIDENCE = 0.5


def _coerce_text(content) -> str:
    """LLM content가 블록 리스트로 와도 문자열로 정규화 (wiki_distiller 선례)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            blk.get("text", "") if isinstance(blk, dict) else str(blk)
            for blk in content
        ]
        return "".join(parts)
    return str(content)


def _strip_code_fence(text: str) -> str:
    """```json ... ``` 코드펜스 제거 (memory extractor 선례)."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[-1]
        if stripped.rstrip().endswith("```"):
            stripped = stripped.rstrip()[:-3]
    return stripped.strip()


class FeedbackWikiDistiller(FeedbackWikiDistillerInterface):
    def __init__(
        self,
        llm,
        logger: LoggerInterface,
        llm_provider: UtilityLLMProviderPort | None = None,
    ) -> None:
        self._llm = llm
        self._logger = logger
        self._llm_provider = llm_provider

    async def _resolve_llm(self):
        """호출 시점의 유효 LLM. admin-default-llm-routing AD-2.

        provider 미주입이거나 해석 실패면 생성자 주입 LLM 으로 낙하한다.
        """
        if self._llm_provider is not None:
            resolved = await self._llm_provider.get(0.0)
            if resolved is not None:
                return resolved
        return self._llm

    @classmethod
    def from_openai(
        cls,
        model_name: str,
        api_key: str,
        logger: LoggerInterface,
        llm_provider: UtilityLLMProviderPort | None = None,
    ):
        """레거시 ChatOpenAI 를 폴백으로 두고, provider 가 있으면 그쪽을 우선한다."""
        from langchain_openai import ChatOpenAI

        return cls(
            ChatOpenAI(model=model_name, api_key=api_key, temperature=0),
            logger,
            llm_provider=llm_provider,
        )

    async def distill_feedback(
        self, question: str, answer: str, feedback_note: str, request_id: str,
        candidates: list[tuple[str, str]] | None = None,
    ) -> FeedbackWikiDraft | None:
        human = (
            f"[사용자 질문]\n{question}\n\n"
            f"[AI 답변]\n{answer}\n\n"
            f"[싫어요 이유]\n{feedback_note}"
        )
        # recurring-feedback-promotion §3-3: 같은 주제 병합 후보
        if candidates:
            listed = "\n".join(f"- {cid}: {title}" for cid, title in candidates)
            human += (
                "\n\n[기존 초안 후보 — 같은 주제면 병합]\n"
                f"{listed}\n"
                '신규 지식이 위 후보 중 하나와 **같은 주제**면 "match_id"에 그 id를 '
                "넣으세요.\n"
                "확실하지 않으면 match_id는 null — 잘못된 병합보다 새 초안이 낫습니다."
            )
        messages = [
            SystemMessage(content=_SYSTEM_PROMPT),
            HumanMessage(content=human),
        ]
        llm = await self._resolve_llm()
        response = await llm.ainvoke(messages)
        return self._parse(_coerce_text(response.content), request_id, candidates)

    def _parse(
        self, text: str, request_id: str,
        candidates: list[tuple[str, str]] | None = None,
    ) -> FeedbackWikiDraft | None:
        try:
            parsed = json.loads(_strip_code_fence(text))
            if not isinstance(parsed, dict):
                raise ValueError("response is not a JSON object")
        except (json.JSONDecodeError, ValueError) as e:
            self._logger.warning(
                "feedback wiki distill response unparsable — skipped",
                request_id=request_id,
                error=str(e),
            )
            return None

        if not parsed.get("worthy"):
            return None
        title = str(parsed.get("title") or "").strip()[:_TITLE_MAX]
        content = str(parsed.get("content") or "").strip()
        if not title or not content:
            self._logger.warning(
                "feedback wiki distill missing title/content — skipped",
                request_id=request_id,
            )
            return None
        return FeedbackWikiDraft(
            title=title, content=content,
            confidence=self._parse_confidence(parsed.get("confidence")),
            match_id=self._parse_match_id(
                parsed.get("match_id"), candidates, request_id
            ),
        )

    def _parse_match_id(
        self, raw, candidates: list[tuple[str, str]] | None, request_id: str,
    ) -> str | None:
        """후보 id 집합에 실재하는 match_id만 인정 — 환각 id 1차 차단.

        Plan SC-2: 후보 밖 id 는 버리되 warning 으로 남긴다(무로그 폐기로 원인
        구분이 안 됐다). null 계열 문자열은 정상적인 '매칭 없음'이라 로그 없음.
        """
        if not candidates or raw is None:
            return None
        value = str(raw).strip()
        if value.lower() in _NO_MATCH:
            return None
        if value in {cid for cid, _ in candidates}:
            return value
        self._logger.warning(
            "feedback wiki distill match_id not in candidates — dropped",
            request_id=request_id,
            match_id=value[:80],
            candidates=len(candidates),
        )
        return None

    @staticmethod
    def _parse_confidence(raw) -> float:
        """0~100 점수를 /100 클램프 — 부재·비수치는 기본값(초안은 유지)."""
        try:
            return WikiPolicy.clamp_confidence(float(raw) / 100.0)
        except (TypeError, ValueError):
            return _DEFAULT_CONFIDENCE
