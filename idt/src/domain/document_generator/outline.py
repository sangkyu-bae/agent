"""문서 유형 초안 정리 정책 (builder-doc-type-guard Design §3.1).

위저드가 요청 문장으로 LLM 에게 받은 섹션 초안을 저장 정책(SectionPolicy·
GenerationTypePolicy)을 통과하는 모양으로 다듬는다. 출력 형식은 LLM 이 아니라
요청 문장의 키워드로 정한다 — 같은 요청이면 항상 같은 형식이 나와야 한다.

⚠️ 외부 의존 금지 — 문자열 처리만 사용하는 순수 규칙.
"""
import re
from collections.abc import Iterable
from dataclasses import dataclass

from src.domain.document_generator.schemas import DocumentSection

MAX_DRAFT_SECTIONS = 10  # 저장 상한(20)보다 작게 — 초안은 사용자가 고칠 출발점
_MAX_NAME = 100
_MAX_DESCRIPTION = 500
_MAX_TITLE = 100
_MAX_GUIDANCE = 500

_DOCX_RE = re.compile(r"word|워드|docx", re.IGNORECASE)
_PDF_RE = re.compile(r"pdf|피디에프", re.IGNORECASE)


@dataclass(frozen=True)
class OutlineDraft:
    name: str
    description: str
    sections: tuple[DocumentSection, ...]
    output_format: str  # "pdf" | "docx"
    degraded: bool


class OutlineDraftPolicy:
    @staticmethod
    def normalize_sections(
        raw: Iterable[tuple[str, str]],
    ) -> tuple[DocumentSection, ...]:
        """(제목, 지침) 목록 → 빈 제목 제거·앞뒤 공백 제거·제목 중복 제거(첫 것 유지)·
        길이 절단·개수 상한."""
        result: list[DocumentSection] = []
        seen: set[str] = set()
        for title, guidance in raw:
            t = (title or "").strip()[:_MAX_TITLE].strip()
            if not t or t in seen:
                continue
            seen.add(t)
            g = (guidance or "").strip()[:_MAX_GUIDANCE]
            result.append(DocumentSection(title=t, guidance=g))
            if len(result) >= MAX_DRAFT_SECTIONS:
                break
        return tuple(result)

    @staticmethod
    def infer_output_format(text: str) -> str:
        """Word 류 언급만 있으면 docx, PDF 언급만 있으면 pdf, 둘 다·없음은 docx."""
        has_docx = bool(_DOCX_RE.search(text or ""))
        has_pdf = bool(_PDF_RE.search(text or ""))
        if has_pdf and not has_docx:
            return "pdf"
        return "docx"

    @staticmethod
    def clamp_name(name: str) -> str:
        return (name or "").strip()[:_MAX_NAME].strip()

    @staticmethod
    def clamp_description(description: str) -> str:
        return (description or "").strip()[:_MAX_DESCRIPTION]
