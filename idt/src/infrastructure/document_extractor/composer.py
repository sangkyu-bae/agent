"""DocumentComposer: 런타임 문서 합성 (Design §4-3, GB2·GB3·GB6).

역할 분리(D6): LLM은 "슬롯 값 결정"만 담당(JSON {key: value|null}).
문서 변형은 순수 문자열 토큰 치환 — 재현성 100%.
"""
import html as html_lib
import json
import re
from dataclasses import dataclass, field
from datetime import date

from src.domain.agent_attachment.value_objects import AttachmentType
from src.domain.document_extractor.exceptions import ComposeError
from src.domain.document_extractor.policies import (
    COMPOSE_GUIDELINES,
    HiddenBlockPolicy,
    SlotGroupPolicy,
    SlotValuePolicy,
    UnfilledSlotPolicy,
)
from src.domain.document_extractor.schemas import DocumentTemplate, TemplateSlot
from src.domain.document_extractor.tool_config import DocumentExtractorToolConfig
from src.domain.hallucination.grounding import INTERNAL_LLM_TAG
from src.domain.llm.message_content import coerce_message_text
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.infrastructure.langsmith.langsmith import (
    DOCUMENT_EXTRACTOR_PROJECT_NAME,
    make_document_extractor_tracer,
)

_CODE_FENCE_RE = re.compile(r"^```[a-zA-Z]*\n|\n```$")

_WEEKDAYS_KO = ("월", "화", "수", "목", "금", "토", "일")


def _today_block(today: date | None = None) -> str:
    """[기준 정보] 블록 — 오늘 날짜는 LLM 이 쓸 수 있는 사실 값이다 (규칙 6)."""
    d = today or date.today()
    return f"[기준 정보]\n오늘 날짜: {d.isoformat()} ({_WEEKDAYS_KO[d.weekday()]})"


@dataclass(frozen=True)
class ComposeResult:
    file_id: str
    filename: str
    filled_slots: dict = field(default_factory=dict)      # {label: value}
    unfilled_labels: list = field(default_factory=list)   # GB6 공란 슬롯 label


class DocumentComposer:
    """지정 템플릿 + 누적 컨텍스트 → 채운 HTML → MCP 변환 → 첨부 저장."""

    def __init__(
        self,
        conversion_adapter,
        attachment_store,
        logger: LoggerInterface,
        docx_filler=None,
    ) -> None:
        self._adapter = conversion_adapter
        self._store = attachment_store
        self._logger = logger
        # Design Ref: docx-format-preserving-fill §4 — 선택 주입.
        # None 이면 기존 HTML 경로만 쓴다.
        self._docx_filler = docx_filler

    async def compose(
        self,
        llm,
        template: DocumentTemplate,
        tool_config: DocumentExtractorToolConfig,
        evidence_block: str,
        conversation_block: str,
        owner_user_id: str,
        request_id: str,
        worker_context_block: str = "",
    ) -> ComposeResult:
        values = await self._decide_slot_values(
            llm, template, evidence_block, conversation_block, request_id,
            worker_context_block,
        )
        # Design Ref: extractor-tokenize-style-skip §6 — 과거에 서식 영역(style 등)에
        # 토큰이 들어간 저장 양식은 그 토큰을 예시값(원문)으로 되돌린 뒤 채운다.
        # Plan SC-4: 값·공란 표시가 CSS 에 들어가 페이지 크기가 깨지는 것을 막는다.
        skeleton, restored = HiddenBlockPolicy.restore_samples(
            template.html_skeleton, template.slots
        )
        if restored:
            self._logger.warning(
                "document_template.hidden_token_restored",
                request_id=request_id,
                template_id=template.id,
                keys=restored,
            )
        html, filled, unfilled = self._replace_tokens(
            template, values, skeleton
        )

        # Plan SC-1: 원본이 Word 면 원본에 직접 채워 서식 보존, 안 되면 HTML 경로
        file_bytes = self._fill_docx(template, tool_config, values, request_id)
        path = "docx_direct"
        if file_bytes is None:
            path = "html"
            file_bytes = await self._adapter.to_document(
                html,
                tool_config.output_format,
                tool_config.mcp_html_to_doc_tool_id,
                request_id,
            )
        filename = f"{template.name}.{tool_config.output_format}"
        stored = self._store.save(
            file_bytes=file_bytes,
            filename=filename,
            attachment_type=AttachmentType.DOCUMENT,
            owner_user_id=owner_user_id,
        )
        self._logger.info(
            "DocumentComposer done",
            request_id=request_id,
            template_id=template.id,
            file_id=stored.file_id,
            filled_count=len(filled),
            unfilled_count=len(unfilled),
            path=path,
        )
        return ComposeResult(
            file_id=stored.file_id,
            filename=stored.filename,
            filled_slots=filled,
            unfilled_labels=unfilled,
        )

    def _fill_docx(
        self,
        template: DocumentTemplate,
        tool_config: DocumentExtractorToolConfig,
        values: dict,
        request_id: str,
    ) -> bytes | None:
        """원본 DOCX 직접 채움 (D6: 원본·출력 모두 docx 일 때만). None = HTML 폴백."""
        if self._docx_filler is None:
            return None
        if template.source_format != "docx" or tool_config.output_format != "docx":
            return None
        result = self._docx_filler.fill(
            template.source_file_ref, template.slots, values, request_id
        )
        if result.file_bytes is None:
            self._logger.warning(
                "DocumentComposer docx fill fallback",
                request_id=request_id,
                template_id=template.id,
                reason=result.reason,
                missing_keys=result.missing_keys,
            )
        return result.file_bytes

    async def _decide_slot_values(
        self,
        llm,
        template: DocumentTemplate,
        evidence_block: str,
        conversation_block: str,
        request_id: str,
        worker_context_block: str = "",
    ) -> dict:
        """LLM 1회(+재시도 1회)로 {key: value|null} 결정 (D6 계약)."""
        # worker-context-injection §4.1 (GAP-01): 에이전트 지침·역할을 앞단에.
        messages = [
            {
                "role": "system",
                "content": worker_context_block + self._build_prompt(template),
            },
            {
                "role": "user",
                "content": (
                    f"{_today_block()}\n\n"
                    f"[근거 자료]\n{evidence_block or '(수집된 근거 없음)'}\n\n"
                    f"[대화]\n{conversation_block or '(대화 없음)'}"
                ),
            },
        ]
        required_keys = {s.key for s in template.slots}
        config = self._build_trace_config(template, request_id)
        last_error = ""
        for attempt in (1, 2):
            response = await llm.ainvoke(messages, config=config)
            content = coerce_message_text(getattr(response, "content", str(response)))
            values, error = self._parse_values(content, required_keys)
            if values is not None:
                # 규칙 7 의 결정적 후처리 — 년/월/일 묶음이 반쪽만 채워지지 않게
                return SlotGroupPolicy.blank_partial_groups(template.slots, values)
            last_error = error
            self._logger.warning(
                "DocumentComposer llm contract violation, retrying",
                request_id=request_id,
                attempt=attempt,
                error=error,
            )
        raise ComposeError(
            f"문서 합성 LLM 응답이 계약(JSON {{key: value|null}})을 위반했습니다: "
            f"{last_error}"
        )

    @staticmethod
    def _build_trace_config(template: DocumentTemplate, request_id: str) -> dict:
        """LangSmith 추적 config — 프로젝트 'document-extractor'로 per-run 기록.

        run_name 'compose:{템플릿명}'으로 어떤 문서를 합성했는지 식별.
        tracer가 None(API 키 없음)이면 callbacks 미설정 — 본 흐름 영향 없음.
        """
        tags = [DOCUMENT_EXTRACTOR_PROJECT_NAME, "compose"]
        config: dict = {
            "run_name": f"compose:{template.name}",
            # agent-stream-noise-fix §4.1 T-2: 합성 JSON은 채팅 스트림에서 뺀다.
            "tags": [*tags, INTERNAL_LLM_TAG],
            "metadata": {
                "request_id": request_id,
                "template_id": template.id,
            },
        }
        tracer = make_document_extractor_tracer(tags=tags)
        if tracer is not None:
            config["callbacks"] = [tracer]
        return config

    @staticmethod
    def _build_prompt(template: DocumentTemplate) -> str:
        slot_lines = "\n".join(
            f"- {s.key} ({s.slot_type}): {s.label}"
            + (f" — {s.description}" if s.description else "")
            + (f" / 힌트: {s.fill_hint}" if s.fill_hint else "")
            # 규칙 8: 예시값 형식을 보여줘야 양식의 고정 문구("연", "개월")를 반복하지 않는다
            + (f" / 예시값 형식: {' '.join(s.sample_value.split())}"
               if s.sample_value and s.slot_type == "value" else "")
            for s in template.slots
        )
        return (
            f"{COMPOSE_GUIDELINES}\n"
            f"[문서]\n{template.name}\n\n"
            f"[슬롯 정의]\n{slot_lines}\n\n"
            f'출력 예시: {{"slot_key": "값", "no_evidence_key": null}}'
        )

    @staticmethod
    def _parse_values(
        content: str, required_keys: set
    ) -> tuple[dict | None, str]:
        text = _CODE_FENCE_RE.sub("", content.strip()).strip()
        try:
            values = json.loads(text)
        except (ValueError, TypeError) as e:
            return None, f"JSON 파싱 실패: {e}"
        if not isinstance(values, dict):
            return None, f"JSON 오브젝트가 아님: {type(values).__name__}"
        missing = required_keys - set(values.keys())
        if missing:
            return None, f"누락된 슬롯 key: {sorted(missing)}"
        return values, ""

    @staticmethod
    def _replace_tokens(
        template: DocumentTemplate, values: dict, skeleton: str | None = None
    ) -> tuple[str, dict, list]:
        """순수 문자열 치환 (재현성 100%). GB6: 공란 → 하이라이트.

        skeleton 을 주면 그 문자열을 치환한다(숨은 영역 복원본).
        """
        html = template.html_skeleton if skeleton is None else skeleton
        filled: dict = {}
        unfilled: list = []
        for slot in template.slots:
            raw = values.get(slot.key)
            if UnfilledSlotPolicy.is_unfilled(raw):
                replacement = UnfilledSlotPolicy.render_unfilled(slot)
                unfilled.append(slot.label)
            else:
                value = SlotValuePolicy.sanitize(str(raw))
                replacement = html_lib.escape(value)
                filled[slot.label] = value
            html = html.replace(slot.anchor, replacement)
        return html, filled, unfilled
