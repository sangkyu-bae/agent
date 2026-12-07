"""문서 유형 초안 생성 (builder-doc-type-guard Design §2.1 / §4.2).

위저드에서 문서생성기를 고르면 요청 문장으로 섹션 아웃라인 초안을 만든다.
LLM 구조화 출력 1회, 실패·시간 초과·0섹션은 degraded 로 돌려준다 — 위저드는
빈 카드로 진행할 수 있어야 한다 (Plan FR-04). 저장하지 않는다.

모델은 UtilityLLMProviderPort 로 호출 시점마다 얻는다 — 관리자 설정 보조 모델을
따라가고(admin-default-llm-routing), 공급자가 감싼 PII 마스킹을 거친다
(pii-masking-integration: 보조 LLM 은 모두 이 공급자를 거친다).
"""
import asyncio

from pydantic import BaseModel, Field

from src.application.document_generator.schemas import (
    OutlineDraftRequest,
    OutlineDraftResponse,
    OutlineSectionDto,
)
from src.domain.document_generator.outline import (
    MAX_DRAFT_SECTIONS,
    OutlineDraft,
    OutlineDraftPolicy,
)
from src.domain.hallucination.grounding import INTERNAL_LLM_TAG
from src.domain.llm.interfaces import UtilityLLMProviderPort
from src.domain.logging.interfaces.logger_interface import LoggerInterface

DEFAULT_TIMEOUT_SECONDS = 20.0


class _SectionOutput(BaseModel):
    title: str = Field(description="섹션 제목 (짧은 한국어 명사구)")
    guidance: str = Field(
        "", description="이 섹션에 쓸 내용·근거 방향 (한국어 1~2문장)"
    )


class _OutlineOutput(BaseModel):
    name: str = Field(description="문서 유형 이름 (예: 투자 검토 보고서)")
    description: str = Field("", description="문서 용도 한 문장")
    sections: list[_SectionOutput] = Field(
        description=f"문서 목차. 3~{MAX_DRAFT_SECTIONS}개, 작성 순서대로"
    )


_SYSTEM_PROMPT = f"""\
당신은 업무 문서의 목차를 설계합니다. 사용자가 만들려는 에이전트 요청을 읽고,
그 에이전트가 매번 작성할 문서의 섹션 목차를 정하세요.

[규칙]
- 요청에 드러난 담당·조사 항목·결과 구성을 섹션으로 옮기세요.
  예: "공시·재무 / 시세 / 종합 의견" → 섹션 3~4개.
- 섹션은 3~{MAX_DRAFT_SECTIONS}개, 작성 순서대로 쓰세요.
- 제목은 짧은 명사구, guidance 는 그 섹션에 쓸 내용과 근거를 1~2문장으로 쓰세요.
- 요청에 없는 수치·사실을 지어내지 마세요. 근거가 없으면 "확인된 자료로만"처럼 쓰세요.
- 출력 형식(PDF/Word)은 정하지 않습니다.
"""


class DraftGenerationOutlineUseCase:
    def __init__(
        self,
        llm_provider: UtilityLLMProviderPort,
        logger: LoggerInterface,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._llm_provider = llm_provider
        self._logger = logger
        self._timeout = timeout_seconds

    async def execute(
        self, request: OutlineDraftRequest, request_id: str
    ) -> OutlineDraftResponse:
        # 형식은 요청 문장 키워드로만 정한다 (LLM 값 사용 안 함 — 결정적).
        output_format = OutlineDraftPolicy.infer_output_format(
            f"{request.user_request} {request.purpose}"
        )
        self._logger.info(
            "DraftGenerationOutline start",
            request_id=request_id, output_format=output_format,
        )
        try:
            llm = await self._llm_provider.get(0.0)
            if llm is None:
                raise RuntimeError("utility LLM unavailable")
            raw: _OutlineOutput = await asyncio.wait_for(
                llm.with_structured_output(_OutlineOutput).ainvoke(
                    self._messages(request),
                    config={
                        "tags": [INTERNAL_LLM_TAG],
                        "run_name": "document_generator.outline_draft",
                    },
                ),
                timeout=self._timeout,
            )
        except Exception as e:  # 시간 초과 포함 — 위저드를 막지 않는다 (FR-04)
            self._logger.warning(
                "DraftGenerationOutline degraded",
                request_id=request_id, exception=e,
            )
            return self._to_response(self._degraded(request, output_format))

        sections = OutlineDraftPolicy.normalize_sections(
            (s.title, s.guidance) for s in raw.sections
        )
        if not sections:
            self._logger.warning(
                "DraftGenerationOutline empty sections", request_id=request_id
            )
            return self._to_response(self._degraded(request, output_format))

        draft = OutlineDraft(
            name=OutlineDraftPolicy.clamp_name(raw.name or request.agent_name),
            description=OutlineDraftPolicy.clamp_description(raw.description),
            sections=sections,
            output_format=output_format,
            degraded=False,
        )
        self._logger.info(
            "DraftGenerationOutline done",
            request_id=request_id, section_count=len(sections),
        )
        return self._to_response(draft)

    @staticmethod
    def _messages(request: OutlineDraftRequest) -> list[dict]:
        lines = [f"[요청]\n{request.user_request}"]
        if request.purpose:
            lines.append(f"[목적]\n{request.purpose}")
        if request.agent_name:
            lines.append(f"[에이전트 이름]\n{request.agent_name}")
        return [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": "\n\n".join(lines)},
        ]

    @staticmethod
    def _degraded(request: OutlineDraftRequest, output_format: str) -> OutlineDraft:
        return OutlineDraft(
            name=OutlineDraftPolicy.clamp_name(request.agent_name),
            description="",
            sections=(),
            output_format=output_format,
            degraded=True,
        )

    @staticmethod
    def _to_response(draft: OutlineDraft) -> OutlineDraftResponse:
        return OutlineDraftResponse(
            name=draft.name,
            description=draft.description,
            sections=[
                OutlineSectionDto(title=s.title, guidance=s.guidance)
                for s in draft.sections
            ],
            output_format=draft.output_format,
            degraded=draft.degraded,
        )
