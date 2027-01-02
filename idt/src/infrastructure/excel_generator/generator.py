"""ExcelGenerator: 하이브리드 소싱 엑셀 생성기 (excel-generator-node Design §2).

시트 계획 LLM 1회 → raw 무손실 복사 / llm 상한 절단 → PandasExcelExporter 변환
→ AgentAttachmentStore 저장 (DocumentGenerator 동형).

excel-generator-spec-ops: raw 시트 연산 명세(ops)는 pandas 실행기가, 컬럼 의미 타입
(column_types)은 exporter가 처리한다. 계획 파싱·검증 실패 시 위반 사유를 붙여
1회 재요청한다 (Design §6.1).
"""
import io
import json
import re
from dataclasses import dataclass, replace
from pathlib import PurePath

from src.domain.agent_attachment.value_objects import AttachmentType
from src.domain.excel.services.excel_merge import skipped_note, skipped_notes
from src.domain.excel_export.schemas import ExcelExportRequest, ExcelSheetData
from src.domain.excel_generator.exceptions import (
    ExcelGenerateError,
    NoExcelDataError,
)
from src.domain.excel_generator.join_key_policy import JOIN_MAX_ROW_RATIO
from src.domain.excel_generator.policies import (
    MAX_LLM_STRUCTURED_ROWS,
    SMALL_SHEET_MAX_COLS,
    SMALL_SHEET_MAX_ROWS,
    parse_raw_index,
    validate_plan,
)
from src.domain.excel_generator.schemas import (
    ExcelGenerateResult,
    RawSourceRef,
    SheetPlanItem,
    SmallSheet,
    TableComputeResult,
)
from src.domain.hallucination.grounding import INTERNAL_LLM_TAG
from src.domain.llm.message_content import coerce_message_text
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.tabular_source.table_extract_policy import TOOL_TABLE_SOURCE_TYPE
from src.infrastructure.excel_generator.ops_executor import (
    OpRejectedError,
    OpsOutcome,
    run_ops,
)

_SAMPLE_ROWS = 5         # 카탈로그에 노출할 원천 샘플 행 수 (Design §2.2)
_INVALID_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")
_MAX_SHEET_NAME_LEN = 31  # Excel 시트명 하드 리밋
_RETRY_ECHO_MAX_CHARS = 4000  # 재요청 시 되돌려 보내는 1차 응답 길이 상한 (Design §6.2)

_PLAN_GUIDELINES = (
    "너는 엑셀 파일 생성 계획을 세우는 도우미다. 아래 재료로 시트 계획 JSON만 출력하라.\n"
    "규칙:\n"
    '1. 출력은 JSON 하나: {"filename": "<파일명>.xlsx", "sheets": [...]}\n'
    "2. [원천 카탈로그]의 데이터를 담을 시트는 "
    '{"source": "raw:<번호>", "sheet_name": "..."} 로 참조만 하라. '
    "카탈로그 데이터를 직접 옮겨 적지 마라.\n"
    # Design §11.3: 원천 가공은 LLM 재작성이 아니라 ops 명세로 (Plan FR-10)
    "3. 원천 데이터의 일부만·정렬·상위 N·집계·계산·피벗이 필요하면 "
    'raw 시트에 "ops" 배열을 붙여라. 숫자를 직접 계산하거나 옮겨 적지 마라. '
    "ops는 적힌 순서대로 실행되고 여러 filter는 AND다.\n"
    '   - {"op": "select", "columns": [...]}\n'
    '   - {"op": "filter", "col": "...", '
    '"cmp": "== | != | > | >= | < | <= | contains | in", "value": ...}\n'
    '   - {"op": "sort", "by": [{"col": "...", "desc": true}]}\n'
    '   - {"op": "top", "n": 10}\n'
    '   - {"op": "groupby", "by": [...], '
    '"agg": [{"col": "...", "fn": "sum | mean | count | min | max", "as": "..."}]}\n'
    # excel-report-pivot-sources Design §3.1·§3.2 (FR-07) — 업무 용어 없이 일반 규칙만
    '   - {"op": "derive", "as": "<새 컬럼>", "expr": ["<컬럼A>", "+", "<컬럼B>"]} '
    "— 컬럼 사이 사칙연산으로 새 컬럼을 만든다. expr는 컬럼명·숫자·"
    '"+" "-" "*" "/" "(" ")" 토큰 배열이다(문자열 식 금지). '
    '부호 반전은 [0, "-", "<컬럼>"]. 덧셈·뺄셈은 빈칸을 0으로 본다.\n'
    '   - {"op": "pivot", "index": ["<행 기준 컬럼>", ...], '
    '"columns": "<열로 펼칠 컬럼>", "values": "<값 컬럼>", '
    '"fn": "sum | mean | count | min | max"} '
    "— 펼칠 컬럼의 값마다 열을 하나씩 만든다(최대 100열, 날짜·숫자 순서로 정렬). "
    "펼친 열 이름은 원천 값 그대로다.\n"
    "   긴 표(<구분>·<기간>·<항목>·<금액> 컬럼)로 기간이 가로인 보고서를 만들 때는 "
    "pivot(index=[<구분>, <기간>], columns=<항목>, values=<금액>) → "
    "derive(항목끼리 계산) → "
    "pivot(index=[<구분>], columns=<기간>, values=<보고할 항목>) "
    "순서로 쓰고, 보고할 항목마다 시트를 하나씩 만든다.\n"
    "4. 검색 결과·대화 등 비정형 재료에서 표를 만들 때만 "
    '{"source": "llm", "sheet_name": "...", "columns": [...], "rows": [[...]]} 를 사용하라.\n'
    '5. 컬럼 표시 형식이 필요하면 "column_types": '
    '{"컬럼명": "text | integer | number | currency | percent | date"} 를 붙여라. '
    "percent는 값이 0~1 비율이거나 '8.9%'처럼 %가 붙은 값일 때 쓴다. "
    # excel-number-format Design §4.3
    'number·currency·percent는 "number:1"처럼 뒤에 소수 자릿수(0~6)를 붙일 수 있다. '
    "사용자가 소수 자리를 말하면 반드시 붙여라. 이미 ×100 한 비율(예: 달성률 107.7)은 "
    'percent가 아니라 "number:1"처럼 쓴다. '
    "컬럼명은 ops 실행 후 결과 컬럼 기준이다. "
    '"*" 키는 이름을 적지 않은 나머지 모든 컬럼(pivot으로 생긴 열 포함)에 적용된다. '
    # claude-agent-e2e-fixes Design §4.3: 퍼센트 컬럼 조건은 % 를 붙여야 비율로 비교된다
    "퍼센트 컬럼의 filter 값은 '5%'처럼 %를 붙여라.\n"
    # excel-report-pivot-sources Design §3.4
    '6. 합계가 필요하면 시트에 "totals": '
    '{"row": {"label": "합계"}, "column": {"label": "합계"}} 를 붙여라. '
    "row는 맨 아래 합계 행, column은 맨 오른쪽 합계 열이고 둘 중 하나만 써도 된다. "
    "숫자 컬럼(integer·number·currency)만 엑셀 SUM 수식으로 합산된다. "
    "합계 행·열을 rows나 ops로 직접 만들지 마라.\n"
    # excel-multi-source-join Design §10.4: 여러 원천 합치기·연결
    '   - {"op": "union", "sources": ["raw:<번호>", ...], '
    '"label_column": "<출처 컬럼>", "labels": ["<이 시트>", "<sources 순서>"...]} '
    "— 같은 모양의 다른 원천을 아래로 이어 붙인다. ops의 맨 앞에만 쓴다. "
    "컬럼은 모두 남고 없는 칸은 비운다. label_column·labels는 생략할 수 있다.\n"
    '   - {"op": "join", "source": "raw:<번호>", "on": ["<키 컬럼>"], '
    '"how": "left | inner", "columns": ["<가져올 컬럼>"]} '
    "— 키가 같은 행끼리 다른 원천의 컬럼을 붙인다. 키 이름이 다르면 "
    '"left_on"·"right_on"을 쓴다. 키는 최대 3개이고 "001"·1·"1.0"은 같은 키로 본다. '
    "가져올 쪽 키가 중복되면 행이 불어나므로 키를 충분히 지정하라.\n"
    '7. 정리할 데이터가 전혀 없으면 {"filename": "", "sheets": []} 를 출력하라.\n'
    "8. JSON 외 다른 텍스트를 출력하지 마라.\n"
    "9. 여러 원천을 합치거나 연결할 때는 union·join을 써라. "
    "원천 데이터를 llm 시트로 옮겨 적지 마라."
)


class ExcelGenerator:
    """소스 카탈로그 + 누적 컨텍스트 → 시트 계획 → xlsx 변환 → 첨부 저장."""

    def __init__(
        self,
        exporter,
        attachment_store,
        logger: LoggerInterface,
        excel_parser=None,
        llm_input_max_chars: int = 20000,
        preview_reader=None,
        join_max_row_ratio: int = JOIN_MAX_ROW_RATIO,
    ) -> None:
        self._exporter = exporter
        # excel-multi-source-join Design §3.4: join 결과 행 상한 배수
        self._join_max_row_ratio = join_max_row_ratio
        self._store = attachment_store
        self._logger = logger
        # P2 (Design §2.2): 첨부 엑셀 직접 파싱용 — 미주입 시 첨부 경로 비활성.
        self._excel_parser = excel_parser
        self._input_max_chars = llm_input_max_chars
        # followup-reinjection-trim Act-1: 작은 결과 시트 값 읽기(수식 계산 포함).
        # 미주입이면 값 반환 없음(기존 동작).
        self._preview_reader = preview_reader

    async def generate(
        self,
        llm,
        *,
        analysis_source: list[dict],
        attachments: list[dict],
        evidence_block: str,
        conversation_block: str,
        owner_user_id: str,
        request_id: str,
        worker_context_block: str = "",
    ) -> ExcelGenerateResult:
        prep = await self._prepare(
            llm, analysis_source, attachments, evidence_block,
            conversation_block, owner_user_id, request_id, worker_context_block,
        )
        filename, items, retried, sheets, truncated, used_raw, notes = prep
        stored, excel_bytes = self._export_and_save(
            filename, sheets, owner_user_id, request_id
        )
        result = ExcelGenerateResult(
            file_id=stored.file_id,
            filename=stored.filename,
            sheet_count=len(sheets),
            total_rows=sum(len(s.rows) for s in sheets),
            truncated=truncated,
            used_raw_source=used_raw,
            empty_columns=_empty_columns(sheets),
            small_sheets=self._small_sheets(excel_bytes, request_id),
            notes=notes,
        )
        self._log_done(result, request_id, retried, items)
        return result

    async def compute(
        self,
        llm,
        *,
        analysis_source: list[dict],
        attachments: list[dict],
        evidence_block: str,
        conversation_block: str,
        request_id: str,
        max_rows: int,
        max_cols: int,
        owner_user_id: str = "",
        worker_context_block: str = "",
    ) -> TableComputeResult:
        """파일 없는 표 계산 (table-compute-worker §3.2).

        generate 와 같은 카탈로그·계획·연산 → 메모리 xlsx → 리더로 표시 값(합계 수식
        계산값 포함). 저장·링크 없음. 원천 없음은 NoExcelDataError.
        """
        if self._preview_reader is None:
            raise ExcelGenerateError("표 계산 리더가 구성되지 않았습니다")
        prep = await self._prepare(
            llm, analysis_source, attachments, evidence_block,
            conversation_block, owner_user_id, request_id, worker_context_block,
        )
        filename, _items, _retried, sheets, _truncated, _used_raw, notes = prep
        excel_bytes = self._export_bytes(filename, sheets, owner_user_id, request_id)
        result = self._read_compute_result(excel_bytes, sheets, max_rows, max_cols)
        # excel-join-reject-surface §3.6: 표 계산 답변도 제외 파일·거부 사유를 안다
        result = replace(result, notes=notes)
        self._logger.info(
            "ExcelGenerator compute done", request_id=request_id,
            sheet_count=len(result.sheets), cut_count=len(result.cut_sheets),
        )
        return result

    async def _prepare(
        self, llm, analysis_source, attachments, evidence_block,
        conversation_block, owner_user_id, request_id, worker_context_block,
    ) -> tuple:
        """카탈로그→계획→연산 (generate·compute 공유, table-compute-worker §3.2)."""
        catalog, sheet_store = self._build_catalog(
            analysis_source, attachments, owner_user_id, request_id
        )
        filename, items, retried, computed, rejected = await self._plan_sheets(
            llm, catalog, sheet_store, evidence_block, conversation_block,
            request_id, worker_context_block,
        )
        if not items:
            raise NoExcelDataError("엑셀로 정리할 데이터가 없습니다")
        sheets, truncated, used_raw, notes = self._materialize(
            items, sheet_store, request_id, computed
        )
        # Design §3.7: 제외된 파일 안내가 먼저, 시트별 실행 메모가 뒤
        # excel-join-reject-surface §3.5: 거부 사유는 그 사이 (Plan SC-1)
        notes = tuple(sheet_store.notes) + rejected + notes
        return filename, items, retried, sheets, truncated, used_raw, notes

    def _read_compute_result(
        self, excel_bytes: bytes, sheets, max_rows: int, max_cols: int,
    ) -> TableComputeResult:
        """메모리 xlsx → 표시 값 (상한 초과 시트는 cut_sheets·전체 행 수 기록)."""
        try:
            read = self._preview_reader.read(
                io.BytesIO(excel_bytes), max_rows, max_cols,
            )
        except Exception as e:  # noqa: BLE001 — 리더 실패는 계산 실패로 안내
            raise ExcelGenerateError(f"계산 결과를 읽지 못했습니다: {e}") from e
        totals = {s.sheet_name: len(s.rows) + (1 if s.totals else 0) for s in sheets}
        return TableComputeResult(
            sheets=tuple(
                SmallSheet(
                    name=r.name, columns=tuple(r.columns),
                    rows=tuple(tuple(row) for row in r.rows),
                )
                for r in read
            ),
            cut_sheets=tuple(r.name for r in read if r.truncated),
            total_rows={r.name: totals.get(r.name, len(r.rows)) for r in read},
        )

    def _log_done(self, result, request_id: str, retried: bool, items) -> None:
        self._logger.info(
            "ExcelGenerator done",
            request_id=request_id,
            file_id=result.file_id,
            sheet_count=result.sheet_count,
            total_rows=result.total_rows,
            truncated=result.truncated,
            retried=retried,  # Design §6.4
            ops_sheet_count=sum(1 for item in items if item.ops),
            # excel-report-pivot-sources Design §6.2
            pivot_sheet_count=sum(1 for item in items if _has_pivot(item)),
            totals_sheet_count=sum(1 for item in items if item.totals),
            empty_columns=list(result.empty_columns),
        )

    # ── 소스 카탈로그 (Design §2.2 P1 > P2) ─────────────────────────────────
    def _build_catalog(
        self, analysis_source, attachments, owner_user_id, request_id,
    ) -> tuple[list[RawSourceRef], "_SheetStore"]:
        catalog: list[RawSourceRef] = []
        store = _SheetStore()
        has_attachment_analysis = False
        for entry in analysis_source or []:
            if not isinstance(entry, dict) or entry.get("kind") != "raw_source":
                continue
            excel = entry.get("excel") or {}
            is_tool = entry.get("source_type") == TOOL_TABLE_SOURCE_TYPE
            has_attachment_analysis = has_attachment_analysis or not is_tool
            self._append_sheets(
                catalog, store, excel.get("sheets") or {},
                origin=_source_label(entry, excel, is_tool),
            )
            # Design §3.7: 분석 단계에서 읽지 못한 파일도 결과에 알린다
            store.notes.extend(skipped_notes(excel))
        # excel-report-pivot-sources Design §3.9: 첨부 분석 원천이 없으면 첨부를 직접
        # 파싱한다 — 도구 표만 있다고 첨부를 건너뛰지 않는다 (P1 > P2 유지).
        if not has_attachment_analysis:
            self._append_attachments(
                catalog, store, attachments, owner_user_id, request_id
            )
        return catalog, store

    @staticmethod
    def _append_sheets(
        catalog, store, sheets: dict, *, origin: str, label_prefix: str = "",
    ) -> None:
        """ExcelData.to_dict()의 sheets 동형 dict → 카탈로그 항목 추가.

        라벨(union 기본 출처값·join 메모)은 "파일 / 시트" — 병합 원천은 시트 키가
        이미 그 모양이라 접두 없이 쓴다 (Design §3.3).
        """
        for name, sheet in sheets.items():
            columns = list(sheet.get("columns") or [])
            if not columns:
                continue
            data = sheet.get("data") or []
            rows = [[row.get(c) for c in columns] for row in data]
            catalog.append(RawSourceRef(
                catalog_idx=len(catalog), origin=origin,
                sheet_name=str(name), columns=columns, row_count=len(rows),
                column_dtypes=dict(sheet.get("dtypes") or {}),
                truncated=sheet.get("truncated") is True,
            ))
            store.append((columns, rows))
            store.labels.append(f"{label_prefix}{name}")

    def _append_attachments(
        self, catalog, store, attachments, owner_user_id, request_id,
    ) -> None:
        if self._excel_parser is None:
            return
        excels = [a for a in attachments or [] if a.get("type") == "excel"]
        multi = len(excels) > 1  # FR-13: 1개면 기존 출처 표기 그대로
        for att in excels:
            file_name = att.get("file_name") or PurePath(
                str(att.get("file_path", "")).replace("\\", "/")
            ).name
            try:
                excel_data = self._excel_parser.parse(
                    att.get("file_path", ""),
                    att.get("user_id") or owner_user_id,
                )
            except Exception as e:  # 파싱 실패 원천은 제외하고 진행 (§6.1 #5)
                self._logger.warning(
                    "ExcelGenerator attachment parse skipped",
                    request_id=request_id, exception=e,
                    file_path=att.get("file_path", ""),
                )
                store.notes.append(skipped_note(file_name, str(e)))
                continue
            self._append_sheets(
                catalog, store,
                excel_data.to_dict().get("sheets") or {},
                origin=f"첨부 {file_name}" if multi else "첨부",
                label_prefix=f"{file_name} / " if multi else "",
            )

    # ── 시트 계획 (LLM 1회, Design §2.2) ────────────────────────────────────
    async def _plan_sheets(
        self, llm, catalog, sheet_store, evidence_block, conversation_block,
        request_id, worker_context_block: str = "",
    ) -> tuple[str, list[SheetPlanItem], bool, dict[int, tuple], tuple[str, ...]]:
        """(파일명, 시트 계획, 재시도 여부, dry-run 결과, 거부 메모).

        실패 시 1회 재요청 (Design §6.1).

        dry-run 결과는 {시트 위치: (컬럼, 행, 절단)} — 실행 단계가 재사용한다.
        거부 메모는 1차 계획에서 상한 초과로 실행하지 않은 연산의 답변용 사유
        (excel-join-reject-surface §3.4) — 재계획이 통과했을 때만 값이 있다.
        """
        messages = self._build_messages(
            catalog, sheet_store, evidence_block, conversation_block,
            worker_context_block,
        )
        catalog_columns = [ref.columns for ref in catalog]
        content = await self._invoke(llm, messages, "excel_generator_plan", request_id)
        first = self._check_plan(content, catalog_columns, sheet_store, request_id)
        if not first.violations:
            return first.filename, first.items, False, first.computed, ()

        # Plan SC-5: 위반 사유를 붙여 1회만 재요청 — LLM 호출 상한 2회
        self._logger.warning(
            "ExcelGenerator plan retry", request_id=request_id,
            violations=first.violations,
        )
        retry_messages = messages + self._retry_messages(content, first.violations)
        content = await self._invoke(
            llm, retry_messages, "excel_generator_plan_retry", request_id
        )
        second = self._check_plan(content, catalog_columns, sheet_store, request_id)
        if second.violations:
            raise ExcelGenerateError(
                "시트 계획이 유효하지 않습니다: " + "; ".join(second.violations)
            )
        return second.filename, second.items, True, second.computed, first.rejected

    def _build_messages(
        self, catalog, sheet_store, evidence_block, conversation_block,
        worker_context_block: str,
    ) -> list[dict]:
        # worker-context-injection §4.1 (GAP-01): 에이전트 지침·역할을 앞단에.
        return [
            {
                "role": "system",
                "content": (
                    worker_context_block
                    + _PLAN_GUIDELINES + "\n\n"
                    + self._render_catalog(catalog, sheet_store)
                ),
            },
            {
                "role": "user",
                "content": self._build_user_content(
                    evidence_block, conversation_block
                ),
            },
        ]

    @staticmethod
    async def _invoke(llm, messages, run_name: str, request_id: str) -> str:
        # agent-stream-noise-fix §4.1 T-1: 계획 JSON은 사람용 문장이 아니다 —
        # 태그가 없으면 실행 중 채팅 스트림에 pivot·derive 명세가 그대로 흐른다.
        config = {
            "run_name": run_name,
            "tags": [INTERNAL_LLM_TAG],
            "metadata": {"request_id": request_id},
        }
        try:
            response = await llm.ainvoke(messages, config=config)
        except Exception as e:  # noqa: BLE001 — LLM 계층 예외 전부 안내 노옵 대상 (§6.1)
            raise ExcelGenerateError(f"시트 계획 생성 오류: {e}") from e
        # thinking 상시 모델(Claude Opus 5.5 등)은 content가 블록 리스트.
        # text 블록만 이어 붙인다 (thinking 블록 제외)
        return coerce_message_text(getattr(response, "content", str(response)))

    def _check_plan(
        self,
        content: str,
        catalog_columns: list[list[str]],
        sheet_store,
        request_id: str,
    ) -> "_PlanCheck":
        """파싱 + 정적 검증 + dry-run. 빈 계획은 위반이 아니라 '데이터 없음'."""
        try:
            filename, items = self._parse_plan(content)
        except ExcelGenerateError:
            violation = "JSON 파싱 실패 — 설명 없이 JSON 하나만 출력해야 합니다"
            return _PlanCheck("", [], [violation], {})
        if not items:
            return _PlanCheck(filename, [], [], {})
        violations = validate_plan(items, len(catalog_columns), catalog_columns)
        if violations:
            return _PlanCheck(filename, items, violations, {})
        violations, computed, rejected = self._dry_run(items, sheet_store, request_id)
        return _PlanCheck(filename, items, violations, computed, tuple(rejected))

    def _dry_run(
        self, items: list[SheetPlanItem], sheet_store, request_id: str,
    ) -> tuple[list[str], dict[int, tuple], list[str]]:
        """Design §1.2·§3.5: pivot 뒤 열 이름은 데이터에 달려 정적으로 알 수 없다.

        ops가 있는 raw 시트를 실제 원천에 실행해 실행 오류를 재시도 사유로 쓰고,
        성공한 결과는 실행 단계가 재사용한다(같은 연산을 두 번 돌리지 않음).
        상한 초과 거부는 답변용 메모로도 모은다 (excel-join-reject-surface §3.2).
        """
        violations: list[str] = []
        rejected: list[str] = []
        computed: dict[int, tuple] = {}
        for pos, item in enumerate(items):
            idx = parse_raw_index(item.source)
            if idx is None or not item.ops:
                continue
            try:
                computed[pos] = self._run_item_ops(idx, item, sheet_store)
            except Exception as e:  # noqa: BLE001 — 실행 오류는 재시도 사유 (§6.1 #3)
                self._logger.error(
                    "ExcelGenerator ops failed", request_id=request_id,
                    sheet_name=item.sheet_name, phase="dry_run", exception=e,
                )
                violations.append(f"시트 '{item.sheet_name}': 연산 실패 — {e}")
                if isinstance(e, OpRejectedError):
                    rejected.append(
                        _rejection_note(item.sheet_name, e, sheet_store)
                    )
        return violations, computed, rejected

    @staticmethod
    def _retry_messages(content: str, violations: list[str]) -> list[dict]:
        problems = "\n".join(f"- {v}" for v in violations)
        return [
            {"role": "assistant", "content": (content or "")[:_RETRY_ECHO_MAX_CHARS]},
            {
                "role": "user",
                "content": (
                    f"위 계획에 다음 문제가 있습니다:\n{problems}\n"
                    "문제를 고친 시트 계획 JSON만 다시 출력하라."
                ),
            },
        ]

    @staticmethod
    def _render_catalog(catalog, sheet_store) -> str:
        """원천 요약만 노출 — 전체 데이터 미노출이 무손실 경로의 전제 (§2.2)."""
        if not catalog:
            return "[원천 카탈로그]\n(구조화 원천 없음)"
        lines = ["[원천 카탈로그]"]
        for ref in catalog:
            _, rows = sheet_store[ref.catalog_idx]
            # Design §11.3: 컬럼 타입 노출 — filter·column_types 작성 근거 (FR-10)
            dtypes = f", 타입: {ref.column_dtypes}" if ref.column_dtypes else ""
            # excel-report-pivot-sources Design §3.9: 사람이 읽는 출처 + 잘림 표시
            cut = " (원천 잘림)" if ref.truncated else ""
            lines.append(
                f"{ref.catalog_idx}. [{ref.origin}] "
                f"시트 '{ref.sheet_name}' — 컬럼: {ref.columns}{dtypes}, "
                f"행수: {ref.row_count}{cut}"
            )
            lines.append(f"   샘플: {rows[:_SAMPLE_ROWS]}")
        return "\n".join(lines)

    def _build_user_content(
        self, evidence_block: str, conversation_block: str
    ) -> str:
        evidence = self._truncate(evidence_block) or "(수집된 근거 없음)"
        conversation = self._truncate(conversation_block) or "(대화 없음)"
        return f"[근거 자료]\n{evidence}\n\n[대화]\n{conversation}"

    def _truncate(self, text: str) -> str:
        return (text or "").strip()[: self._input_max_chars]

    @staticmethod
    def _parse_plan(content: str) -> tuple[str, list[SheetPlanItem]]:
        text = (content or "").strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else ""
            text = text.rsplit("```", 1)[0]
        try:
            data = json.loads(text)
        except ValueError as e:
            raise ExcelGenerateError("시트 계획 JSON 파싱 실패") from e
        if not isinstance(data, dict):
            raise ExcelGenerateError("시트 계획 JSON 파싱 실패")
        items = [
            SheetPlanItem(
                source=str(s.get("source", "")),
                sheet_name=str(s.get("sheet_name") or f"Sheet{i + 1}"),
                columns=s.get("columns"),
                rows=s.get("rows"),
                ops=s.get("ops"),
                column_types=s.get("column_types"),
                totals=s.get("totals"),
            )
            for i, s in enumerate(data.get("sheets") or [])
            if isinstance(s, dict)
        ]
        return str(data.get("filename") or ""), items

    # ── 계획 실행 (raw 무손실 / raw+ops 코드 연산 / llm 상한 절단) ────────────
    def _materialize(
        self,
        items,
        sheet_store,
        request_id: str,
        computed: dict[int, tuple] | None = None,
    ) -> tuple[list[ExcelSheetData], bool, bool, tuple[str, ...]]:
        sheets: list[ExcelSheetData] = []
        truncated = False
        used_raw = False
        used_names: set[str] = set()
        notes: list[str] = []
        for pos, item in enumerate(items):
            outcome = (computed or {}).get(pos) or self._sheet_rows(
                item, sheet_store, request_id
            )
            columns, rows = outcome.columns, outcome.rows
            truncated = truncated or outcome.truncated
            # Design §3.7: 실행 메모는 어느 시트 얘기인지 접두로 밝힌다
            # 경고 표시는 답변 렌더링이 한 번만 붙인다
            notes.extend(
                f"시트 '{item.sheet_name}': {n.removeprefix('⚠️ ')}"
                for n in outcome.notes
            )
            used_raw = used_raw or parse_raw_index(item.source) is not None
            name = ExcelGenerator._unique_sheet_name(
                item.sheet_name, used_names
            )
            sheets.append(ExcelSheetData(
                sheet_name=name, columns=columns, rows=rows,
                column_types=item.column_types, totals=item.totals,
            ))
        return sheets, truncated, used_raw, tuple(notes)

    def _sheet_rows(
        self, item: SheetPlanItem, sheet_store, request_id: str,
    ) -> OpsOutcome:
        """(컬럼, 행, 절단 여부, 메모). Plan SC-1: raw+ops 결과에는 300행 상한 미적용."""
        idx = parse_raw_index(item.source)
        if idx is None:
            rows = list(item.rows or [])
            cut = len(rows) > MAX_LLM_STRUCTURED_ROWS
            return OpsOutcome(
                list(item.columns or []), rows[:MAX_LLM_STRUCTURED_ROWS], cut,
            )
        columns, rows = sheet_store[idx]
        if not item.ops:
            return OpsOutcome(columns, rows, False)
        try:
            return self._run_item_ops(idx, item, sheet_store)
        except Exception as e:  # noqa: BLE001 — Design §6.1 #6: 안내 노옵
            self._logger.error(
                "ExcelGenerator ops failed",
                request_id=request_id, sheet_name=item.sheet_name, exception=e,
            )
            raise ExcelGenerateError(
                f"시트 '{item.sheet_name}' 연산 실패: {e}"
            ) from e

    def _run_item_ops(self, idx: int, item: SheetPlanItem, sheet_store) -> OpsOutcome:
        """Design §3.3: union·join 이 다른 원천을 번호로 조회한다."""
        columns, rows = sheet_store[idx]

        def lookup(i: int) -> tuple[list[str], list[list], str]:
            other_columns, other_rows = sheet_store[i]
            return other_columns, other_rows, _store_label(sheet_store, i)

        return run_ops(
            columns, rows, item.ops, lookup=lookup,
            source_label=_store_label(sheet_store, idx),
            join_max_row_ratio=self._join_max_row_ratio,
        )

    @staticmethod
    def _unique_sheet_name(name: str, used: set[str]) -> str:
        base = _INVALID_SHEET_CHARS.sub("_", name or "Sheet").strip() or "Sheet"
        base = base[:_MAX_SHEET_NAME_LEN]
        candidate, n = base, 2
        while candidate in used:
            suffix = f"_{n}"
            candidate = base[: _MAX_SHEET_NAME_LEN - len(suffix)] + suffix
            n += 1
        used.add(candidate)
        return candidate

    # ── 변환 + 저장 ─────────────────────────────────────────────────────────
    def _export_bytes(self, filename, sheets, owner_user_id, request_id) -> bytes:
        """저장 없이 xlsx 바이트만 (table-compute-worker §3.2)."""
        try:
            return self._exporter.export(
                self._export_request(filename, sheets, owner_user_id, request_id)
            ).excel_bytes
        except RuntimeError as e:
            raise ExcelGenerateError(str(e)) from e

    def _export_request(self, filename, sheets, owner_user_id, request_id):
        return ExcelExportRequest(
            filename=self._safe_filename(filename),
            sheets=sheets,
            request_id=request_id,
            user_id=owner_user_id or "agent",
        )

    def _export_and_save(self, filename, sheets, owner_user_id, request_id):
        request = self._export_request(filename, sheets, owner_user_id, request_id)
        try:
            result = self._exporter.export(request)
            stored = self._store.save(
                file_bytes=result.excel_bytes,
                filename=result.filename,
                attachment_type=AttachmentType.EXCEL,
                owner_user_id=owner_user_id,
            )
            return stored, result.excel_bytes
        except (RuntimeError, OSError) as e:
            # Design §6.1 #6: 변환·디스크 저장 실패 모두 안내 노옵 — 그래프 비중단
            raise ExcelGenerateError(str(e)) from e

    def _small_sheets(self, excel_bytes: bytes, request_id: str) -> tuple:
        """작은 결과 시트의 표시 값 (Act-1). 읽기 실패는 값 없이 계속."""
        if self._preview_reader is None or not excel_bytes:
            return ()
        try:
            sheets = self._preview_reader.read(
                io.BytesIO(excel_bytes), SMALL_SHEET_MAX_ROWS, SMALL_SHEET_MAX_COLS,
            )
        except Exception as e:  # noqa: BLE001 — 값 반환은 부가 기능
            self._logger.warning(
                "small sheet values skipped", request_id=request_id, error=str(e),
            )
            return ()
        return tuple(
            SmallSheet(
                name=s.name, columns=tuple(s.columns),
                rows=tuple(tuple(r) for r in s.rows),
            )
            for s in sheets if not s.truncated
        )

    @staticmethod
    def _safe_filename(filename: str) -> str:
        """경로 컴포넌트 제거 + 기본값 (store 새니타이즈와 이중 방어)."""
        name = PurePath((filename or "").replace("\\", "/")).name.strip()
        if not name:
            return "output.xlsx"
        return name if name.lower().endswith(".xlsx") else f"{name}.xlsx"


class _SheetStore(list):
    """원천 (컬럼, 행) 목록 + 원천별 표시 라벨 + 결과에 알릴 메모 (Design §3.3·§3.7)."""

    def __init__(self) -> None:
        super().__init__()
        self.labels: list[str] = []
        self.notes: list[str] = []


def _store_label(store, idx: int) -> str:
    labels = getattr(store, "labels", None) or []
    return labels[idx] if idx < len(labels) else f"raw:{idx}"


@dataclass(frozen=True)
class _PlanCheck:
    """계획 1회 검증 결과 (excel-join-reject-surface §3.4)."""

    filename: str
    items: list
    violations: list
    computed: dict
    rejected: tuple[str, ...] = ()


_REJECT_PREFIX = (
    # attachment-force-once Design §3.5: 일어난 일만 말한다. 계획은 LLM 이 세우므로
    # "다시 만들어도 같다"는 예측은 사실이 아니다.
    "처음 계획한 연산은 상한을 넘어 실행하지 않았고, "
    "다른 방식으로 파일을 만들었습니다"
)


def _rejection_note(sheet_name: str, err: OpRejectedError, store) -> str:
    """거부 사유 → 답변용 메모. 원천 참조(raw:N)는 파일 라벨로 바꾼다 (§3.3)."""
    reason = err.reason
    idx = parse_raw_index(err.ref)
    label = _store_label(store, idx) if idx is not None else err.ref
    if label != err.ref:
        reason = reason.replace(err.ref, f"「{label}」")
    return f"{_REJECT_PREFIX} — 시트 '{sheet_name}': {reason}"


def _is_blank(value) -> bool:
    if value is None or value != value:  # NaN 포함
        return True
    return isinstance(value, str) and not value.strip()


def _empty_columns(sheets) -> tuple[str, ...]:
    """행이 1개 이상인데 값이 전부 빈 컬럼 → "시트/컬럼" (claude-agent-e2e-fixes §5.6).

    예: 숫자로 해석할 수 없는 컬럼의 groupby mean.
    답변이 빈 값을 감추지 않게 노드 요약에 싣는다.
    """
    found: list[str] = []
    for sheet in sheets:
        if not sheet.rows:
            continue
        for idx, column in enumerate(sheet.columns):
            values = (row[idx] if idx < len(row) else None for row in sheet.rows)
            if all(_is_blank(v) for v in values):
                found.append(f"{sheet.sheet_name}/{column}")
    return tuple(found)


def _source_label(entry: dict, excel: dict, is_tool: bool) -> str:
    """카탈로그 출처 — 도구 표는 도구 이름, 그 밖은 첨부 분석 워커."""
    if is_tool:
        return f"도구 {excel.get('filename') or 'tool'}"
    return f"첨부 분석 {entry.get('origin', 'analysis')}"


def _has_pivot(item: SheetPlanItem) -> bool:
    return any(
        isinstance(op, dict) and op.get("op") == "pivot" for op in item.ops or []
    )
