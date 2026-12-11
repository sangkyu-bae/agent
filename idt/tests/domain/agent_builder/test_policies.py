"""AgentBuilderPolicy / UpdateAgentPolicy 단위 테스트 — mock 금지."""
import pytest

from src.domain.agent_builder.policies import AgentBuilderPolicy, UpdateAgentPolicy
from src.domain.agent_builder.schemas import WorkerDefinition


class TestAgentBuilderPolicy:
    # ── validate_tool_count ─────────────────────────────────────

    def test_validate_tool_count_one_passes(self):
        AgentBuilderPolicy.validate_tool_count(1)  # 예외 없음

    def test_validate_tool_count_max_passes(self):
        # 상한값 자체는 통과 — 정책 상수를 참조해 상한 변경 시 함께 따라간다
        AgentBuilderPolicy.validate_tool_count(AgentBuilderPolicy.MAX_TOOLS)

    def test_validate_tool_count_zero_passes(self):
        # agent-instruction-required: 도구 0개 허용 (하한 제거)
        AgentBuilderPolicy.validate_tool_count(0)  # 예외 없음

    def test_validate_tool_count_over_max_raises(self):
        with pytest.raises(ValueError, match="최대"):
            AgentBuilderPolicy.validate_tool_count(AgentBuilderPolicy.MAX_TOOLS + 1)

    # ── validate_worker_count ───────────────────────────────────

    def test_validate_worker_count_empty_passes(self):
        # agent-instruction-required: 워커 0개 허용 (하한 제거)
        AgentBuilderPolicy.validate_worker_count([])  # 예외 없음

    def test_validate_worker_count_over_max_raises(self):
        workers = [
            WorkerDefinition(
                tool_id=f"tool_{i}", worker_id=f"w_{i}", description="d",
            )
            for i in range(AgentBuilderPolicy.MAX_WORKERS_TOTAL + 1)
        ]
        with pytest.raises(ValueError, match="최대"):
            AgentBuilderPolicy.validate_worker_count(workers)

    # ── validate_system_prompt ──────────────────────────────────

    def test_validate_system_prompt_normal_passes(self):
        AgentBuilderPolicy.validate_system_prompt("짧은 프롬프트")

    # builder-save-robustness FR-01 — 요청 스키마(8000)와 같은 상한
    def test_validate_system_prompt_at_limit_passes(self):
        AgentBuilderPolicy.validate_system_prompt("a" * 8000)

    def test_validate_system_prompt_wizard_length_passes(self):
        """SC-1 — 실측 위저드 지침 4,785자가 저장된다."""
        AgentBuilderPolicy.validate_system_prompt("a" * 4785)

    def test_validate_system_prompt_over_limit_raises(self):
        with pytest.raises(ValueError, match="8000"):
            AgentBuilderPolicy.validate_system_prompt("a" * 8001)

    def test_validate_system_prompt_empty_raises(self):
        # agent-instruction-required: 빈 지침 거부 (자동생성 제거)
        with pytest.raises(ValueError, match="비어"):
            AgentBuilderPolicy.validate_system_prompt("")

    def test_validate_system_prompt_whitespace_only_raises(self):
        with pytest.raises(ValueError, match="비어"):
            AgentBuilderPolicy.validate_system_prompt("   \n\t  ")

    # ── validate_name ───────────────────────────────────────────

    def test_validate_name_normal_passes(self):
        AgentBuilderPolicy.validate_name("AI 뉴스 수집기")

    def test_validate_name_empty_raises(self):
        with pytest.raises(ValueError, match="비어"):
            AgentBuilderPolicy.validate_name("")

    def test_validate_name_whitespace_only_raises(self):
        with pytest.raises(ValueError, match="비어"):
            AgentBuilderPolicy.validate_name("   ")

    def test_validate_name_over_limit_raises(self):
        with pytest.raises(ValueError, match="200"):
            AgentBuilderPolicy.validate_name("a" * 201)


class TestUpdateAgentPolicy:
    def test_validate_update_active_status_passes(self):
        UpdateAgentPolicy.validate_update(status="active", system_prompt="정상 프롬프트")

    def test_validate_update_inactive_status_raises(self):
        with pytest.raises(ValueError, match="비활성화"):
            UpdateAgentPolicy.validate_update(status="inactive", system_prompt=None)

    def test_validate_update_system_prompt_over_limit_raises(self):
        with pytest.raises(ValueError, match="8000"):
            UpdateAgentPolicy.validate_update(status="active", system_prompt="a" * 8001)

    def test_validate_update_wizard_length_passes(self):
        """SC-1 — 4,785자 지침 수정이 통과한다."""
        UpdateAgentPolicy.validate_update(status="active", system_prompt="a" * 4785)

    def test_validate_update_none_system_prompt_passes(self):
        UpdateAgentPolicy.validate_update(status="active", system_prompt=None)

    def test_validate_update_empty_system_prompt_raises(self):
        # agent-instruction-required: 빈 문자열은 '변경 안 함'(None)과 구분되어 거부
        with pytest.raises(ValueError, match="비어"):
            UpdateAgentPolicy.validate_update(status="active", system_prompt="")

    def test_validate_update_whitespace_system_prompt_raises(self):
        with pytest.raises(ValueError, match="비어"):
            UpdateAgentPolicy.validate_update(status="active", system_prompt="   ")
