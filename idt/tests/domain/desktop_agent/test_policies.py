"""windows-desktop-agent §3.2, §7.1, §3.4 — 규칙 단위 테스트.

절차·값 검사는 C#(idt_desktop) 과 같은 예시 파일을 읽어 두 구현이 같은 결과를 내는지 본다.
"""

import json
from pathlib import Path

import pytest
from src.domain.desktop_agent.entities import ParamSpec
from src.domain.desktop_agent.errors import (
    ExternalLlmBlockedError,
    InvalidRunTransitionError,
)
from src.domain.desktop_agent.llm_boundary import (
    Boundary,
    decide_boundary,
    ensure_allowed,
)
from src.domain.desktop_agent.procedure_policy import validate_procedure
from src.domain.desktop_agent.run_policy import RunStatus, ensure_transition
from src.domain.desktop_agent.value_policy import check_value

_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "desktop_contract"


def _load(name: str):
    return json.loads((_DIR / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "path", sorted((_DIR / "procedures").glob("*.json")), ids=lambda p: p.stem
)
def test_valid_procedures(path):
    assert validate_procedure(json.loads(path.read_text(encoding="utf-8"))) == []


@pytest.mark.parametrize(
    "case", _load("invalid_procedures.json"), ids=lambda c: c["case"]
)
def test_invalid_procedures(case):
    found = validate_procedure(case["definition"])
    assert any(
        v.rule == case["rule"] and case["step"] in (None, v.step) for v in found
    ), found


@pytest.mark.parametrize(
    "definition",
    [
        None,
        [],
        {},
        {"target": None, "params": [], "steps": []},
        {"target": {"process": "P", "window": "W"}, "params": None, "steps": [None]},
        {"target": {"process": "P", "window": "W"}, "params": ["x"], "steps": "s"},
    ],
)
def test_malformed_definition_is_r1_not_an_exception(definition):
    assert "R1" in {v.rule for v in validate_procedure(definition)}


@pytest.mark.parametrize("case", _load("values.json"), ids=lambda c: c["case"])
def test_values(case):
    spec = ParamSpec.from_dict(case["spec"])
    # request_text 가 없는 예시는 형식만 본다
    text = (
        case["request_text"]
        if case["request_text"] is not None
        else case["value"] or ""
    )
    assert check_value(spec, case["value"], text) == case["problem"]


@pytest.mark.parametrize(
    ("value", "text", "found"),
    [
        ("C1023", "c1023 고객", True),
        ("C1023", "C1023번 고객", True),
        ("C1023", "C 1023", True),
        ("C1023", "Ｃ１０２３ 조회", True),
        ("C1023", "C10234 고객", False),  # 더 긴 번호의 앞부분
        ("1023", "C91023", False),  # 더 긴 번호의 뒷부분
        ("01012345678", "010-1234-5678로", True),
        (
            "C1023",
            "C1023 010-1234-5678",
            True,
        ),  # 뒤에 다른 숫자가 이어져도 띄어 쓰면 별개
        ("---", "---", False),  # 비교할 글자가 없음
    ],
)
def test_must_appear(value, text, found):
    spec = ParamSpec(
        name="n", label="L", type="string", required=True, must_appear=True
    )
    assert check_value(spec, value, text) == (None if found else "not_in_request")


HOSTS = frozenset({"llm.internal"})


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("llm.internal", Boundary.INTERNAL),
        ("LLM.Internal", Boundary.INTERNAL),
        ("api.openai.com", Boundary.EXTERNAL),
        ("llm.internal.evil.test", Boundary.EXTERNAL),
        ("evil-llm.internal", Boundary.EXTERNAL),
        ("", Boundary.EXTERNAL),
        (None, Boundary.EXTERNAL),
    ],
)
def test_boundary(host, expected):
    assert decide_boundary(host, HOSTS) is expected


# Plan SC: SC-6
@pytest.mark.parametrize(
    ("user", "device", "pc", "ok"),
    [
        ("7", "dev", True, True),
        ("7", "dev", False, False),
        ("8", "dev", True, False),
        ("7", "other", True, False),
    ],
)
def test_external_needs_pc_and_registered_pair(user, device, pc, ok):
    def call(boundary, devices=frozenset({"7:dev"})):
        ensure_allowed(
            boundary,
            user_id=user,
            device_id=device,
            pc_allows_external=pc,
            test_devices=devices,
        )

    call(Boundary.INTERNAL)
    with pytest.raises(ExternalLlmBlockedError):
        call(Boundary.EXTERNAL, frozenset())
    if ok:
        call(Boundary.EXTERNAL)
    else:
        with pytest.raises(ExternalLlmBlockedError):
            call(Boundary.EXTERNAL)


@pytest.mark.parametrize(
    ("before", "after", "ok"),
    [
        ("prepared", "running", True),
        ("prepared", "denied_by_user", True),
        ("prepared", "blocked_by_policy", True),
        ("prepared", "stopped_by_user", True),  # 확인창 1이 떠 있는 동안 중지
        ("prepared", "failed", True),  # 시작 기록을 남기지 못함
        ("prepared", "done", False),  # 실행하지 않은 작업의 완료 보고
        ("prepared", "result_unknown", False),
        ("running", "done", True),
        ("running", "result_unknown", True),
        ("running", "prepared", False),
        ("done", "failed", False),
        ("result_unknown", "done", False),
    ],
)
def test_transitions(before, after, ok):
    if ok:
        ensure_transition(RunStatus(before), RunStatus(after))
    else:
        with pytest.raises(InvalidRunTransitionError):
            ensure_transition(RunStatus(before), RunStatus(after))
