"""purpose_scope — 호출 구간만 purpose 를 바꾸고 끝나면 되돌린다.

reference-direct-answer.

근거 판정 호출이 답변 노드의 purpose(final_answer)로 기록되던 것을
hallucination_check 로 남기기 위해 쓴다.
"""
from unittest.mock import MagicMock, patch

import pytest
from src.application.agent_run.purpose_scope import purpose_scope
from src.domain.agent_run.value_objects import RunPurpose

_CTX = "src.application.agent_run.purpose_scope.get_current_run_context"


class FakeCallback:
    def __init__(self, purpose):
        self.current_purpose = purpose
        self.history = []

    def set_purpose(self, purpose):
        self.history.append(purpose)
        self.current_purpose = purpose


def test_sets_then_restores_previous_purpose():
    cb = FakeCallback(RunPurpose.FINAL_ANSWER)
    with patch(_CTX, return_value=MagicMock(callback=cb)):
        with purpose_scope(RunPurpose.HALLUCINATION_CHECK):
            assert cb.current_purpose is RunPurpose.HALLUCINATION_CHECK
    assert cb.current_purpose is RunPurpose.FINAL_ANSWER


def test_restores_even_when_body_raises():
    cb = FakeCallback(RunPurpose.WORKER)
    with patch(_CTX, return_value=MagicMock(callback=cb)):
        with pytest.raises(RuntimeError):
            with purpose_scope(RunPurpose.HALLUCINATION_CHECK):
                raise RuntimeError("judge down")
    assert cb.current_purpose is RunPurpose.WORKER


def test_no_run_context_is_a_no_op():
    with patch(_CTX, return_value=None):
        with purpose_scope(RunPurpose.HALLUCINATION_CHECK):
            pass


def test_callback_failure_does_not_break_the_call():
    cb = MagicMock()
    cb.set_purpose.side_effect = RuntimeError("obs down")
    with patch(_CTX, return_value=MagicMock(callback=cb)):
        with purpose_scope(RunPurpose.HALLUCINATION_CHECK):
            pass
