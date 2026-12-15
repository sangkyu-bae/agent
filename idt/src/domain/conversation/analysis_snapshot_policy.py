"""분석 원천 데이터 스냅샷의 스키마·상한·선별·렌더 규칙 (순수 도메인, 외부 의존 0).

analysis-data-continuity Design §3.1 (D1):
- 스냅샷 = 한 턴의 분석에 사용된 원천 데이터 묶음. assistant 메시지의
  analysis_data(JSON)로 영속되고, 다음 턴 컨텍스트에 재주입된다.
- 복원은 최근 윈도우가 아니라 세션 전체 히스토리 역순 스캔 (compact 공존).
- 재주입분은 REINJECTED_MARKER로 식별해 다음 턴 수집에서 제외한다.
"""
import math
from datetime import datetime, time

from src.domain.conversation.entities import ConversationMessage
from src.domain.conversation.value_objects import MessageRole

# 재주입 본문 식별자 — 재캡처(스냅샷 앞으로 복사) 방지 (Design §2.2)
REINJECTED_MARKER = "(이전 턴 수집 데이터)"

_QUESTION_MAX_CHARS = 200
# analysis-source-carryover: 복원된 원천 항목 표시 키(원 질문). 저장 전에 제거.
CARRIED_FROM_KEY = "carried_from"
_CONTEXT_BLOCK_HEADER = "[이전 분석 데이터]"
# followup-reinjection-trim Design §3.1: 구조 원천 미리보기 안내(재주입 본문 끝)
CARRIED_PREVIEW_NOTE = (
    "(전체 {rows}행은 엑셀 생성 단계에 구조로 전달됩니다. "
    "표의 개별 값이 필요하면 원천을 다시 읽거나 계산 워커를 쓰세요.)"
)


class AnalysisSnapshotPolicy:
    """스냅샷 빌드(절단·상한) / 선별(최신 N·누적 캡) / 재주입 렌더 규칙."""

    # analysis-source-preservation: 원천(raw_source) 항목 식별 kind.
    RAW_SOURCE_KIND = "raw_source"

    def __init__(
        self,
        item_max_chars: int = 4000,
        total_max_chars: int = 8000,
        retention: int = 2,
        raw_source_max_chars: int = 6000,
        raw_source_total_max_chars: int = 8000,
        raw_source_max_rows: int = 200,
        source_max_cells: int = 200_000,
        carried_preview_rows: int = 5,
    ) -> None:
        self._item_max_chars = item_max_chars
        self._total_max_chars = total_max_chars
        self._retention = retention
        # analysis-source-preservation: raw_source는 비-raw와 독립 budget으로 상한한다
        # (기존 analysis-data-continuity 동작 불변).
        self._raw_source_max_chars = raw_source_max_chars
        self._raw_source_total_max_chars = raw_source_total_max_chars
        self._raw_source_max_rows = raw_source_max_rows
        # analysis-source-carryover Design §3.2: 구조 원천 보관 셀 상한
        self._source_max_cells = source_max_cells
        # followup-reinjection-trim Design §3.1: 구조 복원 원천 미리보기 행 수
        self._carried_preview_rows = carried_preview_rows

    def build_snapshot(self, question: str, items: list[dict]) -> dict | None:
        """수집 항목 → 스냅샷 dict. 유효 항목 0개면 None (엔티티 규칙과 일치).

        - 빈/공백 content 항목 제거, kind별 상한 절단(truncated 표기)
        - kind별 독립 budget 누적 도달 시 해당 kind 이후 항목 드롭
          (raw_source vs 그 외 — raw가 기존 항목 budget을 잠식하지 않음)
        """
        built: list[dict] = []
        total = 0
        raw_total = 0
        for item in items:
            content = str(item.get("content", "")).strip()
            if not content:
                continue
            kind = str(item.get("kind", ""))
            is_raw = kind == self.RAW_SOURCE_KIND
            cap = self._raw_source_max_chars if is_raw else self._item_max_chars
            budget = (
                self._raw_source_total_max_chars if is_raw
                else self._total_max_chars
            )
            truncated = len(content) > cap
            content = content[:cap]
            used = raw_total if is_raw else total
            if used + len(content) > budget:
                continue
            if is_raw:
                raw_total += len(content)
            else:
                total += len(content)
            built.append(
                {
                    "origin": str(item.get("origin", "")),
                    "kind": kind,
                    "content": content,
                    "truncated": truncated,
                }
            )
        if not built:
            return None
        return {
            "version": 1,
            "question": (question or "")[:_QUESTION_MAX_CHARS],
            "items": built,
        }

    def render_raw_source(
        self, excel: dict, max_rows: int | None = None,
    ) -> str | None:
        """ExcelData.to_dict() → 압축 표 텍스트 (행 샘플링 + 상한). 무효 시 None.

        형식:
          [원천 데이터: vac.xlsx]
          # 시트 Sheet1 (12행 × 3열)
          월,사용일수,잔여
          1월,1.0,14
          ... (총 12행 중 2행)
        """
        sheets = (excel or {}).get("sheets")
        if not isinstance(sheets, dict) or not sheets:
            return None
        filename = str((excel or {}).get("filename", "")) or "(파일)"
        limit = self._raw_source_max_rows if max_rows is None else max_rows
        lines: list[str] = [f"[원천 데이터: {filename}]"]
        for name, sheet in sheets.items():
            if not isinstance(sheet, dict):
                continue
            columns = sheet.get("columns") or []
            rows = sheet.get("data") or []
            total_rows = sheet.get("row_count", len(rows))
            shown = rows[:limit]
            lines.append(
                f"# 시트 {name} ({total_rows}행 × {len(columns)}열)"
            )
            lines.append(",".join(str(c) for c in columns))
            for row in shown:
                lines.append(
                    ",".join(str(row.get(c, "")) for c in columns)
                )
            if len(shown) < total_rows:
                lines.append(f"... (총 {total_rows}행 중 {len(shown)}행)")
        body = "\n".join(lines)
        if len(body) <= 1:
            return None
        return body[: self._raw_source_max_chars]

    def carried_preview_needed(self, source: dict) -> bool:
        """글자 사본이 이미 잘리는 큰 원천만 미리보기로 바꾼다 (Act-2, Check G-1).

        행 상한·글자 상한 안에 다 들어가는 작은 원천은 사본을 그대로 둬,
        계산 도구가 없는 에이전트도 이전 표의 값을 답할 수 있게 한다.
        """
        if not _is_source_entry(source):
            return False
        body = self.render_raw_source(source["excel"])
        if not body:
            return False
        return "... (총 " in body or len(body) >= self._raw_source_max_chars

    def render_carried_preview(self, source: dict) -> str | None:
        """복원 원천 → 앞 N행 미리보기 + 안내 1줄. 형식 오류면 None (Design §3.1)."""
        if not _is_source_entry(source):
            return None
        excel = source["excel"]
        body = self.render_raw_source(excel, max_rows=self._carried_preview_rows)
        if not body:
            return None
        rows = sum(
            int(sheet.get("row_count", len(sheet.get("data") or [])))
            for sheet in _sheets(source) if isinstance(sheet, dict)
        )
        return f"{body}\n{CARRIED_PREVIEW_NOTE.format(rows=rows)}"

    def select_recent(self, messages: list[ConversationMessage]) -> list[dict]:
        """turn_index 역순 전체 스캔 → 최신 retention개 (반환은 오래된 것 → 최신).

        누적 크기 상한 초과 시 오래된 스냅샷을 드롭한다(최신 우선, Plan 제약 3).
        analysis-source-preservation: raw_source와 비-raw를 **독립 budget**으로 누적
        해 원천이 비-raw 재주입 선별을 잠식하지 않게 한다(Design §3.3, build_snapshot 동형).
        """
        selected: list[dict] = []
        non_raw_total = 0
        raw_total = 0
        for msg in sorted(
            messages, key=lambda m: m.turn_index.value, reverse=True
        ):
            if len(selected) >= self._retention:
                break
            if msg.role != MessageRole.ASSISTANT or not msg.analysis_data:
                continue
            non_raw, raw = self._snapshot_sizes(msg.analysis_data)
            if selected and (
                non_raw_total + non_raw > self._total_max_chars
                or raw_total + raw > self._raw_source_total_max_chars
            ):
                break
            non_raw_total += non_raw
            raw_total += raw
            selected.append(msg.analysis_data)
        return list(reversed(selected))

    def render_reinjection_body(self, snapshot: dict, item: dict) -> str:
        """재주입 본문 — format_search_result(item["origin"], body)로 감싸 사용."""
        return (
            f"{REINJECTED_MARKER} (질문: {snapshot.get('question', '')})\n"
            f"{item.get('content', '')}"
        )

    def render_context_block(self, snapshots: list[dict]) -> str:
        """General Chat용 system 블록. 스냅샷 없으면 ""."""
        sections: list[str] = []
        for snap in snapshots:
            body = "\n\n".join(
                f"[{it.get('origin', '')}]\n{it.get('content', '')}"
                for it in snap.get("items", [])
            )
            sections.append(f"(질문: {snap.get('question', '')})\n{body}")
        if not sections:
            return ""
        joined = "\n\n---\n\n".join(sections)
        return f"{_CONTEXT_BLOCK_HEADER}\n{joined}"

    @staticmethod
    def is_reinjected(content: str) -> bool:
        """재주입 메시지 판정 — 수집(재캡처)에서 제외하기 위한 식별."""
        return REINJECTED_MARKER in (content or "")

    @staticmethod
    def extract_reinjected_question(content: str) -> str:
        """재주입 본문 헤더의 원 질문 추출 — render_reinjection_body와 쌍.

        형식: "{REINJECTED_MARKER} (질문: {q})" 라인 → q.
        비재주입·형식 불일치 시 "" (data-inventory-requery D1).
        """
        if not AnalysisSnapshotPolicy.is_reinjected(content):
            return ""
        prefix = "(질문: "
        for line in content.splitlines():
            if REINJECTED_MARKER not in line:
                continue
            idx = line.find(prefix)
            if idx == -1:
                return ""
            tail = line[idx + len(prefix):].rstrip()
            return tail[:-1] if tail.endswith(")") else tail
        return ""

    @classmethod
    def _snapshot_sizes(cls, snapshot: dict) -> tuple[int, int]:
        """스냅샷의 (비-raw 문자수, raw_source 문자수) — kind별 독립 누적용."""
        non_raw = 0
        raw = 0
        for it in snapshot.get("items", []):
            size = len(it.get("content", ""))
            if it.get("kind") == cls.RAW_SOURCE_KIND:
                raw += size
            else:
                non_raw += size
        return non_raw, raw

    # ── analysis-source-carryover (구조 원천 저장·복원, Design §3.2) ─────────
    @staticmethod
    def count_cells(sources: list) -> int:
        """시트별 len(data) × len(columns) 합. 형식이 어긋난 항목은 0."""
        return sum(
            _sheet_cells(sheet) for src in sources or [] for sheet in _sheets(src)
        )

    def attach_sources(self, snapshot: dict | None, sources: list) -> dict | None:
        """스냅샷에 구조 원천(sources) 또는 상한 초과 표시(sources_omitted)를 붙인다."""
        if snapshot is None or not sources:
            return snapshot
        cells = self.count_cells(sources)
        if cells > self._source_max_cells:
            return {**snapshot, "sources_omitted": {"cells": cells}}
        # analysis-snapshot-json-safe: 파서가 남긴 날짜·NaN 값을 JSON 컬럼에 맞춘다.
        cleaned = [
            json_safe({k: v for k, v in src.items() if k != CARRIED_FROM_KEY})
            for src in sources if isinstance(src, dict)
        ]
        return {**snapshot, "sources": cleaned}

    def latest_sources(
        self, messages: list[ConversationMessage],
    ) -> tuple[list[dict], dict | None]:
        """가장 최근 assistant 스냅샷 1건의 구조 원천과 상한 초과 정보.

        복원 항목에는 carried_from(원 질문)을 붙인다. 형식이 어긋난 항목은 버린다.
        """
        latest = self.latest_snapshot(messages)
        if latest is None:
            return [], None
        question = str(latest.get("question", ""))
        sources = [
            {**src, CARRIED_FROM_KEY: question}
            for src in latest.get("sources") or []
            if _is_source_entry(src)
        ]
        omitted = latest.get("sources_omitted")
        return sources, omitted if isinstance(omitted, dict) else None

    @staticmethod
    def latest_snapshot(messages: list[ConversationMessage]) -> dict | None:
        """turn_index 가 가장 큰 assistant 스냅샷 (없으면 None)."""
        for msg in sorted(messages, key=lambda m: m.turn_index.value, reverse=True):
            if msg.role == MessageRole.ASSISTANT and msg.analysis_data:
                return msg.analysis_data
        return None


def _sheets(src) -> list:
    excel = src.get("excel") if isinstance(src, dict) else None
    sheets = excel.get("sheets") if isinstance(excel, dict) else None
    return list(sheets.values()) if isinstance(sheets, dict) else []


def _sheet_cells(sheet) -> int:
    if not isinstance(sheet, dict):
        return 0
    return len(sheet.get("data") or []) * len(sheet.get("columns") or [])


def json_safe(value):
    """JSON 컬럼에 그대로 저장할 수 있는 값으로 바꾼다 (새 객체 반환, 입력 불변).

    - 날짜·시각: ISO 문자열(자정이면 날짜만), NaT·NaN·inf: None
    - 넘파이 같은 스칼라: .item() 으로 기본 타입, 그 밖의 객체: str()
    """
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {_json_key(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if hasattr(value, "isoformat"):
        return _iso(value)
    if hasattr(value, "item"):
        return json_safe(value.item())
    return str(value)


def _json_key(key):
    if key is None or isinstance(key, (str, bool, int, float)):
        return key
    return str(json_safe(key))


def _iso(value) -> str | None:
    if value != value:  # NaT
        return None
    if isinstance(value, datetime) and value.time() == time(0) and value.tzinfo is None:
        return value.date().isoformat()
    return value.isoformat()


def _is_source_entry(src) -> bool:
    excel = src.get("excel") if isinstance(src, dict) else None
    return isinstance(excel, dict) and isinstance(excel.get("sheets"), dict)
