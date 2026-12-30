"""windows-desktop-agent §8.2 — API 전체 경로 (SQLite 실세션, 실제 ChatOpenAI + 가짜 HTTP 전송)."""

import asyncio
import copy
import json
import logging
from datetime import datetime
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_openai import ChatOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from src.api import desktop_agent_di as di
from src.domain.auth.entities import User, UserRole, UserStatus
from src.infrastructure.desktop_agent.models import (
    DesktopProcedureModel,
    DesktopRunModel,
)
from src.infrastructure.llm_model.models import LlmModelModel
from src.infrastructure.logging import StructuredLogger
from src.infrastructure.logging.formatters import StructuredFormatter
from src.infrastructure.logging.middleware import (
    ExceptionHandlerMiddleware,
    RequestLoggingMiddleware,
)
from src.infrastructure.persistence.database import get_session
from src.infrastructure.persistence.models.base import Base
from src.interfaces.dependencies.auth import get_current_user

BASE = "/api/v1/desktop"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "desktop_contract"
UPDATE = json.loads(
    (FIXTURES / "procedures/customer_phone_update.json").read_text(encoding="utf-8")
)
MARK = "표식QZX7"
TEXT = "C1023 고객 연락처를 010-1234-5678로 바꿔줘"
TABLES = [
    DesktopProcedureModel.__table__,
    DesktopRunModel.__table__,
    LlmModelModel.__table__,
]


class FakeLlm:
    """LLMFactory 대역. 클라이언트와 해석 경로는 실제 ChatOpenAI 이고 네트워크만 가짜다."""

    def __init__(self):
        self.requests: list[dict] = []
        self.base_url = "https://api.openai.com/v1"
        self.reply: object = {
            "procedure_id": "p1",
            "values": [
                {"name": "customer_no", "value": "C1023"},
                {"name": "phone", "value": "010-1234-5678"},
            ],
        }
        self.status = 200

    def create(self, llm_model, temperature=0.0, reasoning_effort=None):
        return ChatOpenAI(
            model="fake",
            api_key="fake",
            base_url=self.base_url,
            max_retries=0,
            http_async_client=httpx.AsyncClient(
                transport=httpx.MockTransport(self._handle)
            ),
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        if self.status != 200:
            return httpx.Response(
                self.status,
                json={"error": {"message": f"echo {request.content.decode()}"}},
            )
        content = (
            self.reply
            if isinstance(self.reply, str)
            else json.dumps(self.reply, ensure_ascii=False)
        )
        return httpx.Response(
            200,
            json={
                "id": "x",
                "object": "chat.completion",
                "created": 1,
                "model": "fake",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": content},
                    }
                ],
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 5,
                    "total_tokens": 16,
                },
            },
        )


def _user(uid=7, role=UserRole.USER):
    return User(
        email="x@t", password_hash="h", role=role, status=UserStatus.APPROVED, id=uid
    )


class Env:
    def __init__(self, path, monkeypatch):
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}", poolclass=NullPool)
        self.factory = async_sessionmaker(
            engine, expire_on_commit=False, class_=AsyncSession
        )
        self.engine, self.llm, self.user = engine, FakeLlm(), _user()
        self.settings = SimpleNamespace(
            desktop_agent_enabled=True,
            desktop_agent_llm_model_id="m1",
            desktop_agent_external_llm_test_devices=" 7:dev , 9:dev2",
            desktop_agent_internal_llm_hosts="llm.internal",
            anthropic_default_max_output_tokens=16000,
        )
        monkeypatch.setattr(di, "LLMFactory", lambda **_: self.llm)
        self.log = StringIO()
        asyncio.run(self._seed())

    async def _seed(self):
        async with self.engine.begin() as c:
            await c.run_sync(lambda s: Base.metadata.create_all(s, tables=TABLES))
        now = datetime(2026, 12, 30)
        async with self.factory() as s, s.begin():
            s.add(
                LlmModelModel(
                    id="m1",
                    provider="openai",
                    model_name="fake",
                    display_name="Fake 1",
                    api_key_env="X",
                    is_active=True,
                    is_default=False,
                    created_at=now,
                    updated_at=now,
                )
            )

    def _logger(self, name):
        logger = StructuredLogger(name=name, level=logging.DEBUG)
        logger._logger.handlers.clear()
        handler = logging.StreamHandler(self.log)
        handler.setFormatter(StructuredFormatter())
        logger._logger.addHandler(handler)
        return logger

    def client(self) -> TestClient:
        app = FastAPI()
        app.add_middleware(
            RequestLoggingMiddleware,
            logger=self._logger("t_req"),
            body_excluded_prefixes=di.LOG_EXCLUDED_PREFIXES,
        )
        app.add_middleware(
            ExceptionHandlerMiddleware, logger=self._logger("t_exc"), debug=False
        )

        async def session():
            async with self.factory() as s, s.begin():
                yield s

        app.dependency_overrides[get_session] = session
        app.dependency_overrides[get_current_user] = lambda: self.user
        di.wire_desktop_agent(app, self.settings, self._logger("t_desktop"))
        return TestClient(app, raise_server_exceptions=False)

    def rows(self, model) -> list[dict]:
        async def go():
            async with self.factory() as s:
                return [
                    {c.name: getattr(r, c.name) for c in model.__table__.columns}
                    for r in (await s.execute(select(model))).scalars()
                ]

        return asyncio.run(go())

    def register(self, **over):
        self.user = _user(1, UserRole.ADMIN)
        res = self.client().post(
            f"{BASE}/procedures",
            json={
                "procedure_key": "customer-phone-update",
                "name": "고객 연락처 수정",
                "description": "고객의 연락처를 바꾼다",
                "definition": UPDATE,
                **over,
            },
        )
        self.user = _user()
        return res

    def interpret(self, **over):
        return self.client().post(
            f"{BASE}/interpret",
            json={"text": TEXT, "device_id": "dev", "allow_external": True, **over},
        )


@pytest.fixture
def env(tmp_path, monkeypatch):
    e = Env(tmp_path / "t.db", monkeypatch)
    yield e
    asyncio.run(e.engine.dispose())


def _code(res):
    return res.status_code, res.json()["detail"]["code"]


# ── 절차 ──


def test_disabled_module_registers_nothing(env):
    env.settings.desktop_agent_enabled = False
    app = FastAPI()
    before = app.openapi()["paths"]
    app.openapi_schema = None
    assert di.wire_desktop_agent(app, env.settings, env._logger("x")) is False
    assert app.openapi()["paths"] == before
    assert env.client().get(f"{BASE}/procedures").status_code == 404
    assert env.interpret().status_code == 404


def test_only_admin_registers_or_deactivates(env):
    c = env.client()
    assert c.post(f"{BASE}/procedures", json={}).status_code == 403
    pid = env.register().json()["id"]
    assert c.post(f"{BASE}/procedures/{pid}/deactivate").status_code == 403


@pytest.mark.parametrize(
    "case",
    json.loads((FIXTURES / "invalid_procedures.json").read_text(encoding="utf-8")),
    ids=lambda c: c["case"],
)
def test_rule_violation_is_reported(env, case):
    res = env.register(definition=case["definition"])
    assert _code(res) == (422, "INVALID_PROCEDURE")
    assert case["rule"] in {
        v["rule"] for v in res.json()["detail"]["details"]["violations"]
    }
    assert env.rows(DesktopProcedureModel) == []


def test_same_key_makes_a_new_version(env):
    first, second = env.register(), env.register(name="새 이름")
    assert (first.status_code, first.json()["version"], second.json()["version"]) == (
        201,
        1,
        2,
    )
    listed = env.client().get(f"{BASE}/procedures").json()["procedures"]
    assert [(p["version"], p["name"], p["definition"]) for p in listed] == [
        (2, "새 이름", UPDATE)
    ]
    assert sorted(
        (r["version"], r["is_active"]) for r in env.rows(DesktopProcedureModel)
    ) == [(1, False), (2, True)]


def test_deactivated_procedure_is_gone(env):
    pid = env.register().json()["id"]
    env.user = _user(1, UserRole.ADMIN)
    c = env.client()
    assert c.post(f"{BASE}/procedures/{pid}/deactivate").status_code == 204
    assert _code(c.post(f"{BASE}/procedures/{pid}/deactivate")) == (
        404,
        "PROCEDURE_NOT_FOUND",
    )
    assert c.get(f"{BASE}/procedures").json() == {"procedures": []}
    assert _code(
        c.post(f"{BASE}/runs", json={"procedure_id": pid, "device_id": "dev"})
    ) == (404, "PROCEDURE_NOT_FOUND")


# ── 실행 기록 ──


def _run(env):
    pid = env.register().json()["id"]
    res = env.client().post(
        f"{BASE}/runs", json={"procedure_id": pid, "device_id": "dev"}
    )
    assert res.status_code == 201
    return res.json()["run_id"]


def test_run_lifecycle(env):
    rid = _run(env)
    c = env.client()
    put = lambda **b: c.put(f"{BASE}/runs/{rid}", json=b)  # noqa: E731
    assert _code(put(status="done")) == (409, "INVALID_RUN_TRANSITION")
    assert put(status="running", values_edited=True).status_code == 200
    assert put(status="verify_failed", stopped_step=3).status_code == 200
    assert put(status="verify_failed", stopped_step=3).status_code == 200  # 재전송
    assert _code(put(status="done")) == (409, "INVALID_RUN_TRANSITION")
    row = env.rows(DesktopRunModel)[0]
    assert (
        row["status"],
        row["stopped_step"],
        row["values_edited"],
        row["source"],
        row["llm_model_id"],
    ) == ("verify_failed", 3, True, "manual", None)
    assert row["started_at"] and row["finished_at"]


@pytest.mark.parametrize("method", ["create", "start"])
def test_start_that_cannot_be_committed_is_not_reported_as_success(env, method):
    """응답을 먼저 보내면 앱은 기록이 없는 채로 조작을 시작한다."""
    pid = env.register(procedure_key="k2").json()["id"]
    rid = _run(env)
    c = env.client()

    async def broken():
        async with env.factory() as s, s.begin():
            yield s
            raise RuntimeError("commit failed")

    c.app.dependency_overrides[get_session] = broken
    if method == "start":
        res = c.put(f"{BASE}/runs/{rid}", json={"status": "running"})
    else:
        res = c.post(f"{BASE}/runs", json={"procedure_id": pid, "device_id": "dev"})
    assert res.status_code == 500
    assert [r["status"] for r in env.rows(DesktopRunModel)] == ["prepared"]


def test_run_of_another_user(env):
    rid = _run(env)
    env.user = _user(8)
    c = env.client()
    assert _code(c.put(f"{BASE}/runs/{rid}", json={"status": "running"})) == (
        403,
        "NOT_RUN_OWNER",
    )
    assert _code(c.put(f"{BASE}/runs/none", json={"status": "running"})) == (
        404,
        "RUN_NOT_FOUND",
    )
    assert env.rows(DesktopRunModel)[0]["status"] == "prepared"


@pytest.mark.parametrize(
    "body",
    [
        {"status": "prepared"},
        {"status": "x"},
        {"status": "failed", "stopped_step": 0},
        {"status": "failed", "note": MARK},
    ],
)
def test_bad_run_update(env, body):
    res = env.client().put(f"{BASE}/runs/{_run(env)}", json=body)
    assert _code(res) == (422, "INVALID_REQUEST")
    assert MARK not in res.text


# ── LLM 해석 ──


def test_matched(env):
    pid = env.register().json()["id"]
    res = env.interpret()
    body = res.json()
    assert res.status_code == 200, body
    assert (
        body["outcome"],
        body["procedure"]["id"],
        body["procedure"]["definition"],
    ) == ("matched", pid, UPDATE)
    assert body["values"] == [
        {"name": "customer_no", "value": "C1023", "problem": None},
        {"name": "phone", "value": "010-1234-5678", "problem": None},
    ]
    row = env.rows(DesktopRunModel)[0]
    assert (
        row["id"],
        row["user_id"],
        row["source"],
        row["llm_model_id"],
        row["llm_boundary"],
        row["input_tokens"],
        row["output_tokens"],
        row["status"],
    ) == (body["run_id"], "7", "llm", "m1", "external", 11, 5, "prepared")


def test_response_matches_the_shared_example(env):
    env.register()
    body = env.interpret().json()
    body["run_id"] = body["procedure"]["id"] = "ID"
    example = json.loads(
        (FIXTURES / "api/interpret_matched.json").read_text(encoding="utf-8")
    )
    assert body == example
    status = env.client().get(f"{BASE}/status", params={"device_id": "dev"}).json()
    assert status == json.loads(
        (FIXTURES / "api/status_external.json").read_text(encoding="utf-8")
    )


def test_llm_sees_params_but_not_steps_or_real_ids(env):
    pid = env.register().json()["id"]
    env.interpret()
    system, human = env.llm.requests[0]["messages"]
    assert human == {"content": TEXT, "role": "user"}
    assert (
        "customer_no" in system["content"]
        and "고객의 연락처를 바꾼다" in system["content"]
    )
    assert "btnSave" not in system["content"] and pid not in system["content"]


# Plan SC: SC-6. 차단되면 LLM 에 요청이 가지 않는다.
@pytest.mark.parametrize(
    "change",
    ["no_devices", "other_user", "other_device", "pc_denies", "lookalike_host"],
)
def test_external_is_blocked_without_a_call(env, change):
    env.register()
    over = {}
    if change == "no_devices":
        env.settings.desktop_agent_external_llm_test_devices = ""
    elif change == "other_user":
        env.user = _user(8)
    elif change == "other_device":
        over = {"device_id": "dev2"}
    elif change == "pc_denies":
        over = {"allow_external": False}
    else:
        env.user, env.llm.base_url = _user(8), "https://llm.internal.example.test/v1"
    assert _code(env.interpret(**over)) == (403, "EXTERNAL_LLM_BLOCKED")
    assert env.llm.requests == [] and env.rows(DesktopRunModel) == []


def test_internal_model_needs_no_exception(env):
    env.register()
    env.settings.desktop_agent_external_llm_test_devices = ""
    env.llm.base_url = "http://llm.internal:8001/v1"
    assert env.interpret(device_id="any", allow_external=False).status_code == 200
    assert env.rows(DesktopRunModel)[0]["llm_boundary"] == "internal"


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (
            [("customer_no", "C9999"), ("phone", "010-1234-5678")],
            ["not_in_request", None],
        ),
        ([("customer_no", "1023"), ("phone", None)], ["invalid_format", "missing"]),
        (
            [("customer_no", " C1023 "), ("phone", "010-1234-5678"), ("unknown", MARK)],
            [None, None],
        ),
        (
            [
                ("customer_no", "C1023"),
                ("customer_no", "C1024"),
                ("phone", "010-1234-5678"),
            ],
            ["missing", None],
        ),
    ],
)
def test_values_are_checked(env, values, expected):
    env.register()
    env.llm.reply = {
        "procedure_id": "p1",
        "values": [{"name": n, "value": v} for n, v in values],
    }
    body = env.interpret().json()
    assert [v["problem"] for v in body["values"]] == expected
    assert all(v["value"] is None for v in body["values"] if v["problem"])
    assert body["outcome"] == ("needs_input" if any(expected) else "matched")
    assert MARK not in json.dumps(body, ensure_ascii=False)


@pytest.mark.parametrize("pid", [None, "p2", "p0", "customer-phone-update", ""])
def test_unknown_procedure(env, pid):
    env.register()
    env.llm.reply = {"procedure_id": pid, "values": []}
    assert env.interpret().json() == {
        "outcome": "no_procedure",
        "run_id": None,
        "procedure": None,
        "values": [],
    }
    assert env.rows(DesktopRunModel) == []


def test_no_active_procedure_skips_the_call(env):
    assert env.interpret().json()["outcome"] == "no_procedure"
    assert env.llm.requests == []


@pytest.mark.parametrize("model_id", ["", "missing"])
def test_model_not_configured(env, model_id):
    env.register()
    env.settings.desktop_agent_llm_model_id = model_id
    assert _code(env.interpret()) == (503, "LLM_NOT_CONFIGURED")
    status = env.client().get(f"{BASE}/status", params={"device_id": "dev"})
    assert status.json() == {
        "llm": {"boundary": "none", "model": None, "allowed": False}
    }


def test_status_for_unregistered_device(env):
    res = env.client().get(f"{BASE}/status", params={"device_id": "zzz"})
    assert res.json() == {
        "llm": {"boundary": "external", "model": "Fake 1", "allowed": False}
    }
    assert env.llm.requests == []


@pytest.mark.parametrize("text", ["", "   ", "가" * 1001])
def test_text_length(env, text):
    assert _code(env.interpret(text=text)) == (422, "INVALID_REQUEST")


@pytest.mark.parametrize("kind", ["http", "garbage", "timeout"])
def test_llm_failure(env, kind, monkeypatch):
    env.register()
    if kind == "http":
        env.llm.status = 400
    elif kind == "garbage":
        env.llm.reply = f"not json {MARK}"
    else:
        from src.infrastructure.desktop_agent import llm_interpreter

        monkeypatch.setattr(llm_interpreter, "TIMEOUT_SECONDS", 0)
    res = env.interpret(text=f"{TEXT} {MARK}")
    assert _code(res) == (502, "LLM_FAILED")
    assert MARK not in res.text and MARK not in env.log.getvalue()
    assert env.rows(DesktopRunModel) == []


# F1·F2: 요청문과 값은 서버 로그와 DB 에 남지 않는다
def test_text_and_values_are_not_stored_or_logged(env, caplog):
    caplog.set_level(logging.INFO)
    env.register()
    env.log.truncate(0)
    phone = "010-7777-8888"
    env.llm.reply = {
        "procedure_id": "p1",
        "values": [
            {"name": "customer_no", "value": "C1023"},
            {"name": "phone", "value": phone},
        ],
    }
    assert env.interpret(text=f"C1023 {phone} {MARK}").json()["outcome"] == "matched"
    assert env.interpret(text=f"{MARK}" * 300).status_code == 422
    env.client().get(f"{BASE}/status", params={"device_id": MARK})
    env.llm.status = 500
    env.interpret(text=f"C1023 {phone} {MARK}")
    stored = str(env.rows(DesktopRunModel)) + str(env.rows(DesktopProcedureModel))
    logs = env.log.getvalue() + caplog.text
    assert (
        "Request received" in logs and f"{BASE}/interpret" in logs
    )  # 로그 자체는 남는다
    for secret in (MARK, phone, "C1023", "\\ud45c\\uc2dd"):
        assert secret not in stored and secret not in logs, secret


@pytest.fixture
def tracing_on(monkeypatch):
    """추적이 실제로 켜진 환경. 만들려고 한 추적기 수를 돌려준다(전송은 하지 않는다)."""
    from langchain_core.tracers.langchain import LangChainTracer
    from langsmith import utils

    started = []

    def refuse(self, *args, **kwargs):
        started.append(1)
        raise RuntimeError("tracer blocked by test")

    monkeypatch.setattr(LangChainTracer, "__init__", refuse)
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_API_KEY", "fake")
    utils.get_env_var.cache_clear()  # langsmith 는 환경변수를 캐시한다
    yield started
    monkeypatch.undo()
    utils.get_env_var.cache_clear()


def test_no_langsmith_tracer(env, tracing_on):
    # 대조군: 이 환경에서 평범한 LangChain 호출은 추적기를 만든다
    asyncio.run(env.llm.create(None).ainvoke("x"))
    assert tracing_on, "추적이 켜지지 않아 시험이 성립하지 않는다"
    tracing_on.clear()
    env.register()
    assert env.interpret().status_code == 200
    assert tracing_on == []


def test_definition_is_not_mutated(env):
    before = copy.deepcopy(UPDATE)
    env.register()
    env.interpret()
    assert UPDATE == before
