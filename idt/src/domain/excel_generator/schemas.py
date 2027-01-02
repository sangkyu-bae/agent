"""엑셀 생성기 도메인 스키마 (excel-generator-node Design §3.1).

⚠️ 외부 의존(pandas·LangChain·파일 I/O) 금지 — 순수 값/규칙만.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class RawSourceRef:
    """구조화 원천 카탈로그 항목.

    LLM에는 이 요약(컬럼·행수·샘플)만 노출되고 전체 데이터는 코드가 보관한다
    — 무손실 복사 경로의 핵심 (Design §2.2).
    """

    catalog_idx: int
    origin: str
    sheet_name: str
    columns: list[str]
    row_count: int
    # excel-generator-spec-ops Design §3.4: SheetData.dtypes — 카탈로그 타입 노출용
    column_dtypes: dict[str, str] = field(default_factory=dict)
    # excel-report-pivot-sources Design §3.7: 원천이 상한·원천 사정으로 잘렸는지
    truncated: bool = False


@dataclass(frozen=True)
class SheetPlanItem:
    """LLM 시트 계획 항목. source = "raw:<catalog_idx>" | "llm"."""

    source: str
    sheet_name: str
    columns: list[str] | None = None  # llm 시트 전용
    rows: list[list] | None = None    # llm 시트 전용
    # excel-generator-spec-ops Design §3.2~§3.4 (선택 필드, 없으면 기존 동작)
    ops: list[dict] | None = None   # raw 시트 전용 연산 명세
    column_types: dict[str, str] | None = None  # raw·llm 공통 의미 타입
    # excel-report-pivot-sources Design §3.4: 합계 행·열 명세 (없으면 기존 동작)
    totals: dict | None = None


@dataclass(frozen=True)
class SmallSheet:
    """답변 단계로 넘기는 작은 결과 시트 값 (followup-reinjection-trim Act-1).

    셀은 화면 표시 문자열(서식·수식 계산값 반영).
    """

    name: str
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class TableComputeResult:
    """파일 없는 표 계산 결과 (table-compute-worker §3.1).

    sheets 는 상한까지의 표시 값, cut_sheets 는 상한에 걸린 시트 이름,
    total_rows 는 시트별 전체 데이터 행 수.
    """

    sheets: tuple[SmallSheet, ...]
    cut_sheets: tuple[str, ...] = ()
    total_rows: dict[str, int] = field(default_factory=dict)
    # excel-join-reject-surface §3.6: 제외 파일·거부 사유·연결 메모
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExcelGenerateResult:
    """엑셀 생성 결과 — 노드가 다운로드 링크 렌더링에 소비."""

    file_id: str
    filename: str
    sheet_count: int
    total_rows: int
    truncated: bool        # llm 시트가 행 상한으로 잘렸는지
    used_raw_source: bool  # 무손실(raw) 경로 사용 여부
    # claude-agent-e2e-fixes Design §3.5: 행이 있는데 값이 전부 빈 컬럼 "시트/컬럼"
    empty_columns: tuple[str, ...] = ()
    # followup-reinjection-trim Act-1: 작은 결과 시트의 계산된 값(없으면 빈 튜플)
    small_sheets: tuple[SmallSheet, ...] = ()
    # excel-multi-source-join Design §3.7: 제외 파일·join 짝 없음 등 사용자 안내
    notes: tuple[str, ...] = ()
