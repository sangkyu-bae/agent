"""document_extractor 도메인 정책 (Design §2-2).

⚠️ 외부 의존 금지 — 정규식/문자열 처리만 사용하는 순수 규칙.
"""
import re

from src.domain.document_extractor.exceptions import (
    DocumentTooLargeError,
    InvalidDocumentError,
    InvalidSlotError,
    RegenLimitExceededError,
    TemplateTokenMismatchError,
)
from src.domain.document_extractor.schemas import SLOT_KEY_PATTERN, TemplateSlot

# html_skeleton 내 치환 토큰 탐지 — TemplateSlot.anchor와 단일 규칙 쌍
TOKEN_RE = re.compile(r"\{\{([a-zA-Z0-9_]+)\}\}")

# 본문으로 보이지 않는 텍스트 요소 — 프론트 SKIP_TEXT_PARENTS 와 같은 4종
# (extractor-tokenize-style-skip §3.1)
HIDDEN_TEXT_TAGS = ("style", "script", "noscript", "template")

# 확장자 → source_format (v1: PDF/Word만 — Plan 결정 4 원본 포맷 따름)
_ALLOWED_EXTENSIONS: dict[str, str] = {".pdf": "pdf", ".docx": "docx"}

_VALID_SLOT_TYPES = {"value", "generated"}

_MAX_LABEL_LENGTH = 100
_MAX_TEXT_LENGTH = 300      # description / fill_hint
_MAX_SAMPLE_LENGTH = 500

DEFAULT_MAX_SLOTS = 30
MAX_SKELETON_BYTES = 5 * 1024 * 1024  # 5 MiB — MCP 변환 HTML 상한


class DocumentFilePolicy:
    """업로드 파일 검증 — 확장자/빈 파일/크기 (GA2)."""

    @staticmethod
    def resolve_format(filename: str) -> str:
        """확장자 → source_format ("pdf"|"docx"). 미허용 시 InvalidDocumentError."""
        dot = filename.rfind(".")
        ext = filename[dot:].lower() if dot != -1 else ""
        fmt = _ALLOWED_EXTENSIONS.get(ext)
        if fmt is None:
            allowed = ", ".join(sorted(_ALLOWED_EXTENSIONS))
            raise InvalidDocumentError(
                f"지원하지 않는 문서 형식입니다: {filename!r} (허용: {allowed})"
            )
        return fmt

    @classmethod
    def validate(cls, filename: str, size_bytes: int, max_file_mb: int) -> str:
        """검증 후 source_format 반환."""
        fmt = cls.resolve_format(filename)
        if size_bytes <= 0:
            raise InvalidDocumentError("빈 파일은 업로드할 수 없습니다.")
        if size_bytes > max_file_mb * 1024 * 1024:
            raise DocumentTooLargeError(
                f"파일 크기가 최대 {max_file_mb}MB를 초과했습니다."
            )
        return fmt


class SlotPolicy:
    """슬롯 규칙 — 개수/키 패턴/중복/타입/길이."""

    @staticmethod
    def validate(
        slots: list[TemplateSlot], max_slots: int = DEFAULT_MAX_SLOTS
    ) -> None:
        if not slots:
            raise InvalidSlotError("슬롯이 최소 1개 필요합니다.")
        if len(slots) > max_slots:
            raise InvalidSlotError(f"슬롯은 최대 {max_slots}개까지 허용됩니다.")
        seen: set[str] = set()
        for slot in slots:
            SlotPolicy._validate_one(slot)
            if slot.key in seen:
                raise InvalidSlotError(f"중복된 슬롯 key: {slot.key!r}")
            seen.add(slot.key)

    @staticmethod
    def _validate_one(slot: TemplateSlot) -> None:
        if not SLOT_KEY_PATTERN.match(slot.key or ""):
            raise InvalidSlotError(
                f"슬롯 key는 영소문자 시작 + [a-z0-9_] 최대 50자여야 합니다: {slot.key!r}"
            )
        if not slot.label or len(slot.label) > _MAX_LABEL_LENGTH:
            raise InvalidSlotError(
                f"슬롯 label은 1~{_MAX_LABEL_LENGTH}자 필수입니다: key={slot.key!r}"
            )
        if slot.slot_type not in _VALID_SLOT_TYPES:
            raise InvalidSlotError(
                f"slot_type은 value|generated여야 합니다: {slot.slot_type!r}"
            )
        if len(slot.description) > _MAX_TEXT_LENGTH or len(slot.fill_hint) > _MAX_TEXT_LENGTH:
            raise InvalidSlotError(
                f"description/fill_hint는 최대 {_MAX_TEXT_LENGTH}자입니다: key={slot.key!r}"
            )
        if len(slot.sample_value) > _MAX_SAMPLE_LENGTH:
            raise InvalidSlotError(
                f"sample_value는 최대 {_MAX_SAMPLE_LENGTH}자입니다: key={slot.key!r}"
            )


class HiddenBlockPolicy:
    """본문으로 보이지 않는 요소의 내용 구간 (순수 문자열 규칙).

    Design Ref: extractor-tokenize-style-skip §3.1 — 프론트 documentTemplate.ts
    SKIP_TEXT_PARENTS 와 같은 4종(HIDDEN_TEXT_TAGS). 저장 검증·채움·점검 스크립트가
    이 정책 하나를 공유한다. 닫는 태그가 없으면 숨은 구간으로 보지 않는다(보수적).
    """

    # 자기닫힘(<script .../>)은 여는 태그가 아니다 — `(?<!/)>`.
    # `[^<>]` 로 다음 '<' 에서 멈춰 '>' 없는 입력에서도 선형(속성값은 _mask 로 가림).
    _OPEN_RE = re.compile(
        r"<(" + "|".join(HIDDEN_TEXT_TAGS) + r")\b[^<>]*(?<!/)>", re.IGNORECASE
    )
    _CLOSE_RES = {
        tag: re.compile(rf"</{tag}\s*>", re.IGNORECASE) for tag in HIDDEN_TEXT_TAGS
    }
    @staticmethod
    def _mask(html: str) -> str:
        """주석·태그 속성의 따옴표 값을 같은 길이 공백으로 가린 사본 (오프셋 유지).

        Act-1 G-1: 주석·속성값 안의 `<style` 문자열을 여는 태그로 오인하지 않게
        한다. 프론트(DOM)도 주석·속성값을 텍스트로 보지 않으므로 판정이 맞춰진다.
        정규식 역추적을 피하려고 한 번 훑는 스캐너로 구현한다(입력 길이에 선형).
        """
        out = list(html)
        n = len(html)
        i = 0
        while i < n:
            if html.startswith("<!--", i):
                end = html.find("-->", i + 4)
                end = n if end < 0 else end + 3
                out[i:end] = " " * (end - i)
                i = end
            elif html[i] == "<" and i + 1 < n and html[i + 1].isalpha():
                # 태그 안: 따옴표 값만 가리고 '>' 에서 끝낸다
                i += 1
                while i < n and html[i] != ">":
                    if html[i] in "\"'":
                        end = html.find(html[i], i + 1)
                        end = n if end < 0 else end + 1
                        out[i:end] = " " * (end - i)
                        i = end
                    else:
                        i += 1
            else:
                i += 1
        return "".join(out)

    @classmethod
    def spans(cls, html: str) -> list[tuple[int, int]]:
        """내용 구간(여는 태그 뒤 ~ 닫는 태그 앞) 목록. 겹치지 않는다.

        구간은 가린 사본에서 찾고, 오프셋은 원본에 그대로 쓴다. 닫는 태그가 없는
        태그 이름은 이후 검색에서 빼서 입력 길이에 선형으로 끝낸다.
        """
        masked = cls._mask(html)
        spans: list[tuple[int, int]] = []
        unclosed: set[str] = set()
        pos = 0
        while True:
            m = cls._OPEN_RE.search(masked, pos)
            if not m:
                break
            tag = m.group(1).lower()
            if tag in unclosed:
                pos = m.end()
                continue
            close = cls._CLOSE_RES[tag].search(masked, m.end())
            if not close:
                unclosed.add(tag)
                pos = m.end()
                continue
            spans.append((m.end(), close.start()))
            pos = close.end()
        return spans

    @classmethod
    def hidden_tokens(cls, html: str) -> list[str]:
        """숨은 구간 안의 {{key}} key 목록 (출현 순, 중복 제거)."""
        keys: list[str] = []
        for start, end in cls.spans(html):
            for key in TOKEN_RE.findall(html, start, end):
                if key not in keys:
                    keys.append(key)
        return keys

    @classmethod
    def restore_samples(
        cls, html: str, slots: list[TemplateSlot]
    ) -> tuple[str, list[str]]:
        """숨은 구간 안의 {{key}} 를 sample_value 로 되돌린다 (구간 밖은 그대로).

        sample_value 는 원래 그 자리에 있던 원문이므로 escape 하지 않는다.
        슬롯에 없는 key 는 그대로 둔다. 반환: (html, 되돌린 key 목록).
        """
        spans = cls.spans(html)
        if not spans:
            return html, []
        samples = {s.key: s.sample_value for s in slots}
        restored: list[str] = []

        def _replace(m: re.Match) -> str:
            key = m.group(1)
            if key not in samples:
                return m.group(0)
            if key not in restored:
                restored.append(key)
            return samples[key]

        parts: list[str] = []
        cursor = 0
        for start, end in spans:
            parts.append(html[cursor:start])
            parts.append(TOKEN_RE.sub(_replace, html[start:end]))
            cursor = end
        parts.append(html[cursor:])
        return "".join(parts), restored


class TemplateTokenPolicy:
    """html_skeleton ↔ 슬롯 토큰 정합 검증 (D2 — 백엔드는 검증 전담)."""

    @staticmethod
    def validate(html_skeleton: str, slots: list[TemplateSlot]) -> None:
        if not html_skeleton or not html_skeleton.strip():
            raise TemplateTokenMismatchError("html_skeleton이 비어 있습니다.")
        if len(html_skeleton.encode("utf-8")) > MAX_SKELETON_BYTES:
            raise TemplateTokenMismatchError(
                f"html_skeleton이 최대 {MAX_SKELETON_BYTES // (1024 * 1024)}MB를 초과했습니다."
            )
        # Design Ref: extractor-tokenize-style-skip §4 — 누락 검사보다 먼저 본다.
        # 토큰이 서식 영역에만 있으면 "누락"이 아닌 원인 메시지를 줘야 한다.
        hidden = HiddenBlockPolicy.hidden_tokens(html_skeleton)
        if hidden:
            raise TemplateTokenMismatchError(
                f"서식(style/script) 영역에 슬롯 토큰이 있습니다: {hidden} "
                "— 양식을 다시 확정하세요."
            )
        tokens = set(TOKEN_RE.findall(html_skeleton))
        slot_keys = {s.key for s in slots}
        missing = slot_keys - tokens
        if missing:
            raise TemplateTokenMismatchError(
                f"html_skeleton에 슬롯 토큰이 없습니다: {sorted(missing)}"
            )
        undefined = tokens - slot_keys
        if undefined:
            raise TemplateTokenMismatchError(
                f"슬롯에 정의되지 않은 토큰이 있습니다: {sorted(undefined)}"
            )


class RegenPolicy:
    """재추천/재생성 상한 (R5)."""

    @staticmethod
    def validate(regen_count: int, max_regen: int) -> None:
        if regen_count < 0 or regen_count >= max_regen:
            raise RegenLimitExceededError(
                f"추천 재생성 상한({max_regen}회)을 초과했습니다."
            )


class UnfilledSlotPolicy:
    """GB6: 미근거 = 공란 판정 + 하이라이트 마크업 (하드 규칙)."""

    @staticmethod
    def is_unfilled(value: str | None) -> bool:
        return value is None or not value.strip()

    UNFILLED_MARKER = "[미기재]"

    @staticmethod
    def render_unfilled(slot: TemplateSlot) -> str:
        """공란 슬롯 표식 — 사람이 채울 지점을 하이라이트(Plan 결정 6).

        [미기재] 텍스트 병기(D8): html→docx 엔진(htmldocx)이 mark 배경
        스타일을 소실해도 표식이 산출물에 생존하도록 한다 (PoC 실측).

        라벨은 병기하지 않는다 (2026-11-06 사용자 피드백): 양식에는 이미
        라벨("문서번호:")이 있어 "[미기재] 문서번호"가 중복되고, 년/월/일처럼
        한 줄에 여러 슬롯이 있으면 "[미기재] 심의일자년 [미기재] 심의일자일"이
        된다. 어느 슬롯인지는 data-unfilled 속성으로 남긴다.
        """
        return (
            f'<mark data-unfilled="{slot.key}" '
            f'style="background:#FFF3B0">{UnfilledSlotPolicy.UNFILLED_MARKER}</mark>'
        )


class SlotGroupPolicy:
    """같은 라벨을 공유하는 슬롯 묶음의 일관성 (예: 심의일자 → 년/월/일 3슬롯).

    추출기는 "2026년 11월 06일" 같은 값을 라벨은 같고 key 만 다른 슬롯 여러 개로
    쪼갠다. LLM 이 그중 일부만 채우면 "[미기재]년 11월 [미기재]일"처럼 반쪽짜리
    값이 된다. 묶음은 전부 채우거나 전부 비운다 — 결정적 후처리라 프롬프트
    규칙이 지켜지지 않아도 성립한다.
    """

    @staticmethod
    def blank_partial_groups(slots: list[TemplateSlot], values: dict) -> dict:
        """라벨 묶음 중 하나라도 공란이면 묶음 전체를 None 으로 만든 사본을 반환."""
        groups: dict[str, list[str]] = {}
        for slot in slots:
            groups.setdefault(slot.label.strip(), []).append(slot.key)
        result = dict(values)
        for keys in groups.values():
            if len(keys) < 2:
                continue
            if any(UnfilledSlotPolicy.is_unfilled(result.get(k)) for k in keys):
                for k in keys:
                    result[k] = None
        return result


class SampleSpanPolicy:
    """예시값(sample_value) 위치 계산 — 원본 DOCX 직접 채움용 (순수 문자열 규칙).

    Design Ref: docx-format-preserving-fill §3.1 — 프론트 tokenizeHtml 과 같은 의미:
    공백 차이를 무시하고 첫 출현을 찾는다. 반환 구간은 원본 text 인덱스이며
    매칭 글자 사이의 공백은 구간에 포함된다(함께 지워진다).
    """

    @staticmethod
    def find_span(text: str, sample: str) -> tuple[int, int] | None:
        needle = "".join(ch for ch in sample if not ch.isspace())
        if not needle:
            return None
        positions = [i for i, ch in enumerate(text) if not ch.isspace()]
        haystack = "".join(text[i] for i in positions)
        at = haystack.find(needle)
        if at < 0:
            return None
        return positions[at], positions[at + len(needle) - 1] + 1

    @staticmethod
    def split_span(
        lengths: list[int], span: tuple[int, int]
    ) -> list[tuple[int, int, int]]:
        """구간을 세그먼트별 [(index, local_start, local_end)]로 나눈다.

        빈 조각은 제외한다.
        """
        start, end = span
        parts: list[tuple[int, int, int]] = []
        offset = 0
        for index, length in enumerate(lengths):
            lo, hi = max(start, offset), min(end, offset + length)
            if lo < hi:
                parts.append((index, lo - offset, hi - offset))
            offset += length
        return parts


class SlotValuePolicy:
    """채움 값 정제 — 토큰 주입 방지. HTML escape는 치환기(composer) 책임."""

    @staticmethod
    def sanitize(value: str) -> str:
        return value.replace("{{", "").replace("}}", "")


class HtmlSanitizePolicy:
    """추출 HTML 방어적 정제 (R7 방어 1선 — 프론트 sandbox iframe이 2선).

    화이트리스트 파서 도입 없이 위험 요소만 제거하는 보수적 규칙:
    script/iframe/object/embed 태그, on* 이벤트 속성, javascript: URL.
    """

    _SCRIPT_RE = re.compile(
        r"<\s*(script|iframe|object|embed)\b[^>]*>.*?<\s*/\s*\1\s*>",
        re.IGNORECASE | re.DOTALL,
    )
    _VOID_DANGEROUS_RE = re.compile(
        r"<\s*(script|iframe|object|embed)\b[^>]*/?>", re.IGNORECASE
    )
    _EVENT_ATTR_RE = re.compile(
        r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE
    )
    _JS_URL_RE = re.compile(r"javascript\s*:", re.IGNORECASE)

    @classmethod
    def clean(cls, html: str) -> str:
        cleaned = cls._SCRIPT_RE.sub("", html)
        cleaned = cls._VOID_DANGEROUS_RE.sub("", cleaned)
        cleaned = cls._EVENT_ATTR_RE.sub("", cleaned)
        cleaned = cls._JS_URL_RE.sub("", cleaned)
        return cleaned


class TemplateSampleExposurePolicy:
    """저장 양식 조회 시 슬롯 예시값 노출 판정 (extractor-template-preview Design §4.2).

    예시값은 원본 문서의 실값(실명·금액)이다. 포크는 원작자의 template_id 를 공유하므로
    조회 에이전트의 소유자가 아니라 양식을 만든 에이전트의 소유자 기준으로 판정한다.
    """

    @staticmethod
    def can_view_samples(viewer_user_id: str, origin_owner_id: str | None) -> bool:
        return origin_owner_id is not None and viewer_user_id == origin_owner_id


# ── 작성/근거 지침 (D1 — 합성 프롬프트 인라인 상수, GB5·GB6) ─────────────────
COMPOSE_GUIDELINES = """당신은 등록된 문서 양식(템플릿)의 슬롯을 채우는 문서 작성 담당자입니다.

규칙 (반드시 준수):
1. 출력은 JSON 오브젝트 하나만. 모든 슬롯 key를 포함하고, 그 외 텍스트를 출력하지 않는다.
2. value 슬롯: 대화나 [근거 자료]에 명시된 사실 값만 사용한다. 단위·표기는 원문 그대로 옮긴다.
3. generated 슬롯: [근거 자료]에 있는 내용만 기반으로 서술한다. 근거에 없는 주장·수치를 만들지 않는다.
4. 근거가 없는 슬롯은 반드시 null로 둔다. 추정·창작·일반 상식으로 채우는 것을 금지한다. (미근거 = 공란)
5. 값에 HTML 태그나 {{ }} 토큰을 포함하지 않는다.
6. 날짜 슬롯: [기준 정보]의 오늘 날짜는 사실 값이다. 작성일·심의일·신청일처럼
   "이 문서를 만드는 날"을 뜻하는 슬롯은 대화나 근거에 다른 날짜가 명시되지 않는 한
   오늘 날짜로 채운다. 과거 사건의 날짜(계약일·감정일 등)는 근거에 있을 때만 채운다.
7. 같은 라벨을 공유하는 슬롯 묶음(예: 심의일자의 년/월/일)은 전부 채우거나
   전부 null로 둔다. 일부만 채우지 않는다.
8. value 슬롯 값은 "예시값 형식"과 같은 모양으로 쓴다. 양식에 이미 있는 앞뒤 문구
   (예: 예시값이 "5.8%"이면 "연 5.8%"가 아니라 "5.8%", 예시값이 "36"이면 "36개월"이
   아니라 "36")를 값에 반복하지 않는다.
"""
