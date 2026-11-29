"""document-theme module-6 백엔드 E2E (인프로세스 TestClient, 실 DB·MCP·LLM).

cwd = worktree idt. 출력: OUT 디렉터리(파일·report.json).
SC-1 PDF / SC-2 Word / FR-10 미리보기 / FR-09 테마 삭제 폴백 / §4.1 조회 정보.
테스트 데이터: 테마·[E2E] 에이전트를 만들고 끝에 소프트 삭제한다.
"""
import base64
import io
import json
import os
import re
import sys
import traceback
from pathlib import Path

TOOL = "mcp_6dd5c675-dae8-454d-9cc0-7e8c71f46977"  # 로컬 Doc Convert MCP (8003)
os.environ["DOCUMENT_GENERATOR_HTML_TO_DOC_TOOL_ID"] = TOOL
sys.path.insert(0, os.getcwd())

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
report: dict = {"steps": []}


def step(name, **data):
    report["steps"].append({"step": name, **data})
    print(name, json.dumps(data, ensure_ascii=True)[:300], flush=True)


def logo_data_url() -> str:
    buf = io.BytesIO()
    img = Image.new("RGB", (240, 60), "#1F3864")
    img.paste((192, 0, 0), (8, 8, 52, 52))
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


SPEC = {
    "font": "pretendard", "body_size_pt": 10.5, "line_height": 1.6,
    "h1": {"size_pt": 20, "bold": True}, "h2": {"size_pt": 14, "bold": True},
    "h3": {"size_pt": 12, "bold": True},
    "color_heading": "#1F3864", "color_accent": "#C00000",
    "table_header_bg": "#D9E2F3", "table_header_fg": "#1F3864",
    "page_size": "A4", "orientation": "portrait",
    "margin_mm": {"top": 25, "bottom": 25, "left": 20, "right": 20},
    "header_text": "대외비 · 여신심사부", "logo_position": "left",
    "footer_text": "상상인플러스저축은행", "page_number": True,
}
QUERY = (
    "아래 정보로 여신 심사 보고서를 작성해줘. 차주: (주)가나상사, 업종: 식품 도매, "
    "신청금액 5억원, 기간 3년, 최근 3년 매출 120억·135억·150억원, 부채비율 180%, "
    "담보: 공장 부동산 감정가 8억원. 매출 추이는 표로 정리하고 중요한 위험 요인은 굵게 강조해줘."
)
FILE_RE = re.compile(r"/api/v1/document-extractor/files/([0-9a-zA-Z]+)")


def run_and_download(c, H, agent_id, label, ext):
    r = c.post(f"/api/v1/agents/{agent_id}/run", headers=H,
               json={"query": QUERY, "user_id": "7", "persist_conversation": False})
    answer = r.json().get("answer", "") if r.status_code == 200 else r.text[:500]
    m = FILE_RE.search(answer or "")
    step(f"run_{label}", status=r.status_code, file=bool(m), answer=answer[:200])
    if not m:
        return None
    f = c.get(f"/api/v1/document-extractor/files/{m.group(1)}", headers=H)
    path = OUT / f"{label}.{ext}"
    path.write_bytes(f.content)
    step(f"download_{label}", status=f.status_code, bytes=len(f.content), path=str(path))
    return path


def gen_type(output_format, theme_id):
    return {
        "name": "여신 심사 보고서",
        "description": "여신 심사 결과 보고",
        "sections": [{"title": "개요", "guidance": ""}, {"title": "차주 현황", "guidance": "매출 추이 표 포함"},
                     {"title": "심사 의견", "guidance": "위험 요인 강조"}],
        "output_format": output_format,
        "mcp_html_to_doc_tool_id": TOOL,
        "theme_id": theme_id,
    }


def main():
    from src.api.main import app
    from src.infrastructure.auth.jwt_adapter import JWTAdapter
    from src.infrastructure.config.auth_config import AuthConfig

    with TestClient(app, raise_server_exceptions=False) as c:
        token = JWTAdapter(AuthConfig()).create_access_token(7, "admin")
        H = {"Authorization": f"Bearer {token}"}
        agent_id = theme_id = None
        try:
            logo = logo_data_url()
            r = c.post("/api/v1/document-themes", headers=H, json={
                "name": "[E2E] 여신 보고서 테마", "spec": SPEC, "logo_data_url": logo})
            step("theme_create", status=r.status_code, body=r.json() if r.status_code < 300 else r.text[:300])
            theme_id = r.json()["id"]

            r = c.get("/api/v1/document-themes", headers=H, params={"scope": "mine"})
            step("theme_list", status=r.status_code,
                 found=[t["name"] for t in r.json().get("themes", []) if t["id"] == theme_id])

            r = c.post("/api/v1/document-themes/preview", headers=H,
                       json={"spec": SPEC, "logo_data_url": logo})
            (OUT / "preview.pdf").write_bytes(r.content)
            step("preview", status=r.status_code, ctype=r.headers.get("content-type"),
                 bytes=len(r.content))

            r = c.post("/api/v1/agents", headers=H, json={
                "user_request": "여신 심사 보고서 작성", "name": "[E2E] 테마 보고서봇",
                "system_prompt": "사용자가 준 정보만으로 여신 심사 보고서를 문서생성기로 작성한다. "
                                 "검색하지 않는다.",
                "tool_ids": ["document_generator"],
                "document_generation_type": gen_type("pdf", theme_id),
            })
            step("agent_create", status=r.status_code, body=r.text[:300])
            agent_id = r.json()["agent_id"]

            r = c.get(f"/api/v1/agents/{agent_id}", headers=H)
            info = r.json().get("document_generation_type") or {}
            step("agent_get", status=r.status_code, theme_id=info.get("theme_id"),
                 theme_name=info.get("theme_name"), theme_available=info.get("theme_available"))
            r = c.get(f"/api/v1/document-themes/{theme_id}", headers=H)
            step("theme_usage", usage_count=r.json().get("usage_count"))

            run_and_download(c, H, agent_id, "run_pdf", "pdf")

            r = c.patch(f"/api/v1/agents/{agent_id}", headers=H,
                        json={"document_generation_type": gen_type("docx", theme_id)})
            step("agent_to_docx", status=r.status_code, body=r.text[:200])
            run_and_download(c, H, agent_id, "run_docx", "docx")

            r = c.delete(f"/api/v1/document-themes/{theme_id}", headers=H)
            step("theme_delete", status=r.status_code)
            r = c.get(f"/api/v1/agents/{agent_id}", headers=H)
            info = r.json().get("document_generation_type") or {}
            step("agent_get_after_delete", theme_available=info.get("theme_available"),
                 theme_name=info.get("theme_name"))
            r = c.patch(f"/api/v1/agents/{agent_id}", headers=H,
                        json={"document_generation_type": gen_type("pdf", theme_id)})
            step("agent_resave_same_deleted_theme(D17)", status=r.status_code)
            run_and_download(c, H, agent_id, "run_after_delete", "pdf")
        except Exception:
            step("error", trace=traceback.format_exc()[-1500:])
        finally:
            if agent_id:
                r = c.delete(f"/api/v1/agents/{agent_id}", headers=H)
                step("cleanup_agent", status=r.status_code)
            if theme_id:
                r = c.delete(f"/api/v1/document-themes/{theme_id}", headers=H)
                step("cleanup_theme", status=r.status_code)
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


main()
