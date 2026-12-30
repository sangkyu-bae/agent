"""절차 등록 규칙 R1~R6. Design Ref: windows-desktop-agent §3.1, §3.2.

C#(idt_desktop ProcedureValidator)과 같은 예시 파일(tests/fixtures/desktop_contract)로 검사한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

MAX_STEPS = 50
MAX_TIMEOUT_SECONDS = 60
MAX_PATTERN_LENGTH = 200

_CONTROL_TYPES = {
    "button",
    "check_box",
    "combo_box",
    "edit",
    "list",
    "list_item",
    "menu_item",
    "radio_button",
    "tab_item",
    "text",
}
_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
_PARAM_NAME = re.compile(r"[a-z][a-z0-9_]*")

# 필드 이름 → (허용 형, 필수 여부). 필수가 아니면 null 을 허용한다.
_ROOT = {"target": (dict, True), "params": (list, True), "steps": (list, True)}
_WINDOW = {"process": (str, True), "window": (str, True)}
_PARAM = {
    "name": (str, True),
    "label": (str, True),
    "type": (str, True),
    "required": (bool, True),
    "pattern": (str, False),
    "options": (list, False),
    "must_appear": (bool, False),
}
_STEP = {
    "op": (str, True),
    "target": (dict, False),
    "window": (str, False),
    "value": (str, False),
    "item": (str, False),
    "label": (str, False),
    "equals": (str, False),
    "confirm": (bool, False),
    "timeout_seconds": (int, False),
}
_TARGET = {
    "automation_id": (str, False),
    "name": (str, False),
    "control_type": (str, False),
}
# 동작마다 반드시 있어야 하는 필드. 다른 동작의 필드는 쓸 수 없다.
_OP_FIELD = {
    "window": "window",
    "set_value": "value",
    "select": "item",
    "invoke": None,
    "read": "label",
    "expect": "equals",
}


@dataclass(frozen=True)
class Violation:
    rule: str
    step: int | None
    message: str


def validate_procedure(definition: Any) -> list[Violation]:
    """위반이 없으면 빈 목록. 형식(R1)이 틀리면 나머지 규칙은 보지 않는다."""
    found = _check_shape(definition)
    if found:
        return found
    params, steps = definition["params"], definition["steps"]
    found += _check_params(params)
    if not 1 <= len(steps) <= MAX_STEPS:
        found.append(Violation("R5", None, f"단계는 1~{MAX_STEPS}개여야 한다"))
    found += _no_brace(None, definition["target"].values())
    names = {p["name"] for p in params}
    for number, step in enumerate(steps, start=1):
        found += _check_step(step, number) + _check_placeholders(step, number, names)
    return found + _check_confirm_steps(steps)


def _check_shape(definition: Any) -> list[Violation]:
    found = _fields(definition, _ROOT, None, "절차")
    if found:
        return found
    found += _fields(definition["target"], _WINDOW, None, "target")
    for param in definition["params"]:
        found += _fields(param, _PARAM, None, "params")
    for number, step in enumerate(definition["steps"], start=1):
        found += _fields(step, _STEP, number, "steps")
        if isinstance(step, dict) and isinstance(step.get("target"), dict):
            found += _fields(step["target"], _TARGET, number, "target")
    return found or _check_choices(definition)


def _fields(raw: Any, spec: dict, step: int | None, where: str) -> list[Violation]:
    if not isinstance(raw, dict):
        return [Violation("R1", step, f"{where}: 객체여야 한다")]
    found = [
        Violation("R1", step, f"{where}: 모르는 필드 {k}") for k in raw if k not in spec
    ]
    for name, (kind, required) in spec.items():
        value = raw.get(name)
        # bool 은 int 의 하위 형이라 형을 그대로 비교한다
        if (value is None and required) or (
            value is not None and type(value) is not kind
        ):
            found.append(Violation("R1", step, f"{where}: {name} 형식"))
    return found


def _check_choices(definition: dict) -> list[Violation]:
    found = []
    for p in definition["params"]:
        options = p.get("options") or []
        if p["type"] not in ("string", "date", "enum") or any(
            type(o) is not str for o in options
        ):
            found.append(Violation("R1", None, "params: type 또는 options 형식"))
        elif p["type"] == "enum" and not options:
            found.append(Violation("R1", None, "params: enum 에는 options 가 필요하다"))
    for number, s in enumerate(definition["steps"], start=1):
        control = (s.get("target") or {}).get("control_type")
        if s["op"] not in _OP_FIELD or (
            control is not None and control not in _CONTROL_TYPES
        ):
            found.append(
                Violation("R1", number, "steps: 허용하지 않는 op 또는 control_type")
            )
    return found


def _check_params(params: list[dict]) -> list[Violation]:
    found = []
    if len({p["name"] for p in params}) != len(params):
        found.append(Violation("R2", None, "입력값 이름이 겹친다"))
    for p in params:
        if not _PARAM_NAME.fullmatch(p["name"]):
            found.append(Violation("R2", None, f"입력값 이름 형식: {p['name']}"))
        if p.get("pattern") is not None and not _is_pattern(p["pattern"]):
            found.append(
                Violation(
                    "R6", None, f"{p['name']}: pattern 을 해석할 수 없거나 너무 길다"
                )
            )
    return found


def _is_pattern(pattern: str) -> bool:
    if len(pattern) > MAX_PATTERN_LENGTH:
        return False
    try:
        re.compile(pattern)
    except re.error:
        return False
    return True


def _check_step(step: dict, number: int) -> list[Violation]:
    found = []
    timeout = step.get("timeout_seconds")
    if timeout is not None and not 1 <= timeout <= MAX_TIMEOUT_SECONDS:
        found.append(
            Violation("R5", number, f"timeout_seconds 는 1~{MAX_TIMEOUT_SECONDS}")
        )
    own = _OP_FIELD[step["op"]]
    for name in ("window", "value", "item", "label", "equals"):
        if (step.get(name) is not None) != (name == own):
            found.append(Violation("R1", number, f"{step['op']} 단계의 {name}"))
    if step.get("confirm") is not None and step["op"] != "invoke":
        found.append(Violation("R1", number, "confirm 은 invoke 에만 쓴다"))
    return found + _check_target(step, number)


def _check_target(step: dict, number: int) -> list[Violation]:
    target = step.get("target")
    if step["op"] == "window":
        return (
            [Violation("R1", number, "window 에는 target 을 쓰지 않는다")]
            if target is not None
            else []
        )
    # 종류만으로는 어떤 요소인지 알 수 없으므로 이름이나 ID 를 요구한다
    if any(((target or {}).get(k) or "").strip() for k in ("automation_id", "name")):
        return []
    return [Violation("R3", number, "target 에 automation_id 나 name 이 필요하다")]


def _check_placeholders(step: dict, number: int, names: set[str]) -> list[Violation]:
    found = []
    for text in (step.get("value"), step.get("item"), step.get("equals")):
        if text is None:
            continue
        if re.search(r"[{}]", _PLACEHOLDER.sub("", text)):
            found.append(Violation("R2", number, "짝이 맞지 않는 중괄호"))
        found += [
            Violation("R2", number, f"선언하지 않은 입력값: {n}")
            for n in _PLACEHOLDER.findall(text)
            if n not in names
        ]
    # 입력값이 조작 대상을 바꾸지 못하게 한다
    return found + _no_brace(
        number,
        [step.get("window"), step.get("label"), *(step.get("target") or {}).values()],
    )


def _no_brace(number: int | None, texts) -> list[Violation]:
    if any(t and re.search(r"[{}]", t) for t in texts):
        return [Violation("R2", number, "이 필드에는 입력값을 쓸 수 없다")]
    return []


def _check_confirm_steps(steps: list[dict]) -> list[Violation]:
    found = []
    expects = [i for i, s in enumerate(steps) if s["op"] == "expect"]
    for i, step in enumerate(steps):
        if not step.get("confirm"):
            continue
        if not any(e < i for e in expects):
            found.append(Violation("R4", i + 1, "앞에 expect 가 필요하다"))
        if not any(e > i for e in expects):
            found.append(Violation("R4", i + 1, "뒤에 expect 가 필요하다"))
    return found
