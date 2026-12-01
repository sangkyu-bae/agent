"""실 E2E: 팀별·월별 인건비/판관비 보고서를 3경로(첨부·위키·DB)로 생성·대조.

Design Ref: excel-report-pivot-sources Design §8.4 (E1~E4), Plan SC-2·SC-3·SC-7

⚠️ 실 LLM·실 DB·실 MCP 를 쓴다. 비용이 든다. pytest 수집 대상이 아니다.

준비:
  1. python scripts/demo_ledger/generate.py <data_dir>          # 4종 산출
  2. 로컬 MySQL 에 <data_dir>/ledger_demo_seed.sql 적용 + 읽기 전용 계정 ledger_ro
  3. mcp-ledger-server 를 SSE 로 기동 (기본 http://127.0.0.1:8013/sse)

사용 (idt/ 에서):
    E2E_MODEL=claude-sonnet-5-5 E2E_PATHS=attach,wiki,db \\
        python scripts/e2e_excel_report_sources.py <.env> <data_dir> <out_dir>

흐름: TestClient 기동 → 모델·원장 MCP 등록(이름으로 재사용)·도구 동기화 → [L3] 에이전트
생성 → 위키 문서 생성 → 경로별 실행(실패 시 1회 재시도) → 산출 xlsx 다운로드 →
수식 셀 확인 + 미리보기 리더 값으로 기대값 대조 → 경로 간 대조 → 에이전트 soft delete.
MCP 등록·원장 DB 는 남긴다(재검증·시연용).
"""

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

MODEL = os.environ.get("E2E_MODEL", "claude-sonnet-5-5")
PATHS = os.environ.get("E2E_PATHS", "attach,wiki,db").split(",")
USER_ID = int(os.environ.get("E2E_USER_ID", "7"))
MCP_URL = os.environ.get("E2E_LEDGER_MCP_URL", "http://127.0.0.1:8013/sse")
MCP_NAME = "데모 원장 MCP"
WIKI_TITLE = "2026년 부서별 인건비·경비 (데모)"
os.environ["UTILITY_LLM_MODEL_NAME"] = MODEL
os.environ["GROUNDING_JUDGE_MODEL"] = MODEL

from dotenv import load_dotenv  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
load_dotenv(sys.argv[1])
sys.path.insert(0, os.getcwd())
DATA = Path(sys.argv[2])
OUT = Path(sys.argv[3]) / f"out_{MODEL}"
OUT.mkdir(parents=True, exist_ok=True)

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402
from src.api.main import app  # noqa: E402
from src.infrastructure.auth.jwt_adapter import JWTAdapter  # noqa: E402
from src.infrastructure.config.auth_config import AuthConfig  # noqa: E402
from src.infrastructure.excel.preview_reader import ExcelPreviewReader  # noqa: E402

ITEMS = ["급여", "퇴직급여", "인건비합계", "경비", "판관비합계"]
EXPECTED = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))
DEPARTMENTS = list(EXPECTED["급여"]["rows"])
MONTHS = list(EXPECTED["급여"]["column_totals"])

SYSTEM_PROMPT = """# 역할
너는 재무팀 보고서 작성 담당이다. 사용자가 지정한 원천(첨부 엑셀, 위키 문서, 원장 조회 도구) 하나에서
데이터를 가져와 보고용 엑셀 파일을 만든다.

# 원칙
- 숫자는 원천에서 나온 값만 쓴다. 합계·차감 같은 계산을 직접 하거나 숫자를 옮겨 적지 않는다 —
  Excel 파일 생성 도구가 원천 표로 직접 계산한다.
- 사용자가 지정한 원천만 쓴다.
- 최종 답변에는 시트 구성과 다운로드 링크를 짧게 적는다.
"""

REPORT_SPEC = (
    "2026년 1~12월 부서별·월별 급여, 퇴직급여, 인건비합계(급여+퇴직급여), 경비, "
    "판관비합계(인건비합계+경비) 보고서를 엑셀로 만들어줘. "
    "항목마다 시트를 하나씩(시트 이름은 항목 이름 그대로) 만들고, 행은 부서, 열은 1~12월과 "
    "연간합계, 마지막 행은 합계로 해줘. 금액은 원 단위 천 단위 구분."
)
SOURCE_TEXT = {
    "attach": "원천은 첨부한 원장 엑셀 파일만 사용해.",
    "wiki": f"원천은 에이전트 위키 문서 '{WIKI_TITLE}'의 표만 사용해.",
    "db": "원천은 원장 조회 도구(ledger_query)로 2026-01~2026-12 전체를 조회한 결과만 사용해.",
}
report: list[str] = []


def log(*parts) -> None:
    line = " ".join(str(p) for p in parts)
    print(line)
    report.append(line)


# ── 1. 준비 (모델·MCP·에이전트·위키) ─────────────────────────────────────────
def _ensure_model(c: TestClient, h: dict) -> str:
    body = c.get(
        "/api/v1/llm-models", headers=h, params={"include_inactive": True}
    ).json()
    for m in body if isinstance(body, list) else body.get("models", []):
        if m.get("model_name") == MODEL:
            return m["id"]
    r = c.post(
        "/api/v1/llm-models",
        headers=h,
        json={
            "provider": "anthropic",
            "model_name": MODEL,
            "display_name": MODEL,
            "description": "E2E 확인용",
            "api_key_env": "ANTHROPIC_API_KEY",
            "is_active": True,
            "is_default": False,
            "supports_vision": True,
        },
    )
    r.raise_for_status()
    return r.json()["id"]


def _ensure_mcp(c: TestClient, h: dict) -> list[str]:
    """이름으로 재사용, 없으면 등록 → 동기화 → 이 서버의 카탈로그 도구 id."""
    servers = c.get("/api/v1/mcp-registry", headers=h).json()
    items = (
        servers
        if isinstance(servers, list)
        else servers.get("servers", servers.get("items", []))
    )
    server_id = next((s["id"] for s in items if s.get("name") == MCP_NAME), None)
    if server_id is None:
        reg = (
            json.loads((DATA / "registration.json").read_text(encoding="utf-8"))
            if (DATA / "registration.json").exists()
            else {}
        )
        r = c.post(
            "/api/v1/mcp-registry",
            headers=h,
            json={
                "user_id": str(USER_ID),
                "name": MCP_NAME,
                "description": reg.get(
                    "description", "부서·기간·계정별 금액 원장 조회 (데모)"
                ),
                "endpoint": MCP_URL,
                "transport": "sse",
                "input_schema": reg.get("input_schema"),
            },
        )
        r.raise_for_status()
        server_id = r.json()["id"]
    sync = c.post(
        "/api/v1/tool-catalog/sync", headers=h, json={"mcp_server_id": server_id}
    )
    log("mcp sync:", sync.status_code, sync.text[:120])
    tools = c.get("/api/v1/tool-catalog", headers=h).json()["tools"]
    ids = [t["tool_id"] for t in tools if t.get("mcp_server_id") == server_id]
    log("mcp tools:", ids)
    return ids


def _create_agent(c: TestClient, h: dict, model_id: str, tool_ids: list[str]) -> str:
    r = c.post(
        "/api/v1/agents",
        headers=h,
        json={
            "user_request": "원장 데이터로 부서별 월별 보고 엑셀을 만드는 에이전트",
            "name": "[L3] 부서별 인건비 보고서 E2E",
            "llm_model_id": model_id,
            "tool_ids": ["excel_export", "wiki_read"] + tool_ids,
            "system_prompt": SYSTEM_PROMPT,
            "max_iterations": 10,
        },
    )
    r.raise_for_status()
    return r.json().get("agent_id") or r.json().get("id")


def _create_wiki(c: TestClient, h: dict, agent_id: str) -> None:
    r = c.post(
        "/api/v1/wiki",
        headers=h,
        json={
            "agent_id": agent_id,
            "title": WIKI_TITLE,
            "path": "재무",
            "content": (DATA / "ledger_demo_wiki.md").read_text(encoding="utf-8"),
        },
    )
    log("wiki create:", r.status_code)
    r.raise_for_status()


# ── 2. 실행·다운로드 ────────────────────────────────────────────────────────
def _run(c: TestClient, h: dict, agent_id: str, path: str, attempt: int) -> dict:
    payload: dict = {
        "query": f"{REPORT_SPEC}\n{SOURCE_TEXT[path]}",
        "user_id": str(USER_ID),
        "persist_conversation": False,
    }
    if path == "attach":
        payload["attachments"] = [
            {
                "type": "excel",
                "file_path": str((DATA / "ledger_demo.xlsx").resolve()),
                "user_id": str(USER_ID),
            }
        ]
    t0 = time.time()
    r = c.post(f"/api/v1/agents/{agent_id}/run", headers=h, json=payload, timeout=1800)
    run = {
        "status": r.status_code,
        "elapsed_s": round(time.time() - t0, 1),
        "body": r.json(),
    }
    (OUT / f"run_{path}_{attempt}.json").write_text(
        json.dumps(run, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return run


def _download(c: TestClient, h: dict, run: dict, path: str) -> list[Path]:
    answer = json.dumps(run["body"], ensure_ascii=False)
    files = []
    for file_id in dict.fromkeys(
        re.findall(r"/document-extractor/files/([0-9a-f]{32})", answer)
    ):
        d = c.get(f"/api/v1/document-extractor/files/{file_id}", headers=h)
        if d.status_code == 200:
            out = OUT / f"result_{path}_{file_id}.xlsx"
            out.write_bytes(d.content)
            files.append(out)
    return files


# ── 3. 검증 ────────────────────────────────────────────────────────────────
def _month(label: str) -> str | None:
    m = re.search(r"(\d{4})-(\d{2})", label) or re.search(r"(\d{1,2})\s*월", label)
    if not m:
        return None
    month = int(m.group(2) if m.lastindex == 2 else m.group(1))
    return f"2026-{month:02d}" if 1 <= month <= 12 else None


def _num(v: str):
    if v in ("", None):
        return None
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return f"TEXT:{v}"


def _item_of(sheet_name: str) -> str | None:
    hits = [i for i in ITEMS if i in sheet_name.replace(" ", "")]
    return max(hits, key=len) if hits else None


def _extract(sheet) -> dict:
    """미리보기 리더 결과 → {rows: {부서: {월: 값}}, row_totals, column_totals, grand_total}."""
    months = {i: _month(h) for i, h in enumerate(sheet.columns)}
    total_col = next(
        (i for i, h in enumerate(sheet.columns) if i and months[i] is None), None
    )
    out = {"rows": {}, "row_totals": {}, "column_totals": {}, "grand_total": None}
    for row in sheet.rows:
        key = row[0]
        values = {months[i]: _num(v) for i, v in enumerate(row) if months.get(i)}
        total = _num(row[total_col]) if total_col is not None else "MISSING"
        if key in DEPARTMENTS:
            out["rows"][key] = values
            out["row_totals"][key] = total
        elif "합계" in key or key.strip() in ("계", "총계"):
            out["column_totals"] = values
            out["grand_total"] = total
    return out


def _compare(item: str, got: dict) -> list[str]:
    exp = EXPECTED[item]
    errs: list[str] = []

    def chk(where: str, e, g) -> None:
        if (e is None and g is not None) or (
            e is not None and (g is None or isinstance(g, str) or abs(g - e) > 0.5)
        ):
            errs.append(f"{item} {where}: 기대 {e} / 실제 {g}")

    for d in DEPARTMENTS:
        for m in MONTHS:
            chk(f"{d} {m}", exp["rows"][d][m], got["rows"].get(d, {}).get(m, "MISSING"))
        chk(f"{d} 연간합계", exp["row_totals"][d], got["row_totals"].get(d, "MISSING"))
    for m in MONTHS:
        chk(
            f"합계행 {m}",
            exp["column_totals"][m],
            got["column_totals"].get(m, "MISSING"),
        )
    chk("총계", exp["grand_total"], got["grand_total"])
    return errs


def _formula_check(path: Path) -> list[str]:
    """SC-2: 합계 행·열 셀이 =SUM 수식인지."""
    wb = load_workbook(path, data_only=False)
    issues = []
    for ws in wb.worksheets:
        formulas = sum(
            1
            for row in ws.iter_rows()
            for c in row
            if isinstance(c.value, str) and c.value.upper().startswith("=SUM(")
        )
        if formulas < len(DEPARTMENTS) + len(MONTHS):
            issues.append(f"{ws.title}: SUM 수식 {formulas}개")
    return issues


def verify(files: list[Path], path: str) -> tuple[bool, dict]:
    if not files:
        log(f"[{path}] 산출 xlsx 없음")
        return False, {}
    target = files[-1]
    sheets = ExcelPreviewReader().read(str(target), 100, 50)
    found: dict[str, dict] = {}
    for s in sheets:
        item = _item_of(s.name)
        if item and item not in found:
            found[item] = _extract(s)
    errs = [f"시트 없음: {i}" for i in ITEMS if i not in found]
    for item, got in found.items():
        errs += _compare(item, got)
    formula_issues = _formula_check(target)
    log(
        f"[{path}] 시트 {[s.name for s in sheets]} / 불일치 {len(errs)}건 / 수식 문제 {formula_issues}"
    )
    for e in errs[:15]:
        log("   ", e)
    return not errs and not formula_issues, found


async def query_db(run_id: str, path: str) -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.connect() as conn:
        steps = (
            await conn.execute(
                text(
                    "SELECT step_index, node_name, status, output_summary FROM ai_run_step "
                    "WHERE run_id=:r ORDER BY step_index"
                ),
                {"r": run_id},
            )
        ).all()
        log(f"[{path}] 단계 {len(steps)}개: " + " → ".join(s[1] for s in steps))
        calls = (
            await conn.execute(
                text(
                    "SELECT model_name, prompt_tokens, completion_tokens FROM ai_llm_call "
                    "WHERE run_id=:r"
                ),
                {"r": run_id},
            )
        ).all()
        log(
            f"[{path}] LLM {len(calls)}회, in {sum(c[1] or 0 for c in calls)} / "
            f"out {sum(c[2] or 0 for c in calls)} 토큰"
        )
    await engine.dispose()


def main() -> None:
    results: dict[str, dict] = {}
    run_ids: dict[str, str] = {}
    with TestClient(app, raise_server_exceptions=False) as c:
        h = {
            "Authorization": f"Bearer {JWTAdapter(AuthConfig()).create_access_token(USER_ID, 'admin')}"
        }
        agent_id = _create_agent(c, h, _ensure_model(c, h), _ensure_mcp(c, h))
        try:
            _create_wiki(c, h, agent_id)
            for path in PATHS:
                for attempt in (1, 2):
                    run = _run(c, h, agent_id, path, attempt)
                    log(
                        f"\n[{path}#{attempt}] HTTP {run['status']} / {run['elapsed_s']}s"
                    )
                    log(
                        "   답변:",
                        (run["body"].get("answer") or "")[:400].replace("\n", " / "),
                    )
                    run_ids[f"{path}#{attempt}"] = run["body"].get("run_id") or ""
                    ok, found = verify(_download(c, h, run, path), path)
                    results[path] = {"ok": ok, "found": found, "attempts": attempt}
                    if ok:
                        break
        finally:
            log(
                "agent deleted",
                c.delete(f"/api/v1/agents/{agent_id}", headers=h).status_code,
            )
    for key, rid in run_ids.items():
        if rid:
            asyncio.run(query_db(rid, key))
    ok_paths = [p for p in PATHS if results.get(p, {}).get("ok")]
    same = len({json.dumps(results[p]["found"], sort_keys=True) for p in ok_paths}) <= 1
    # Python 3.11 호환 — f-string 안에서 바깥 따옴표를 다시 쓰지 않는다
    summary = ", ".join(f"{p}={results.get(p, {}).get('ok')}" for p in PATHS)
    cross = same if len(ok_paths) > 1 else "N/A"
    log(f"\n결과: {summary} / 경로 간 동일(E4): {cross}")
    (OUT / "report.txt").write_text("\n".join(report), encoding="utf-8")


if __name__ == "__main__":
    main()
