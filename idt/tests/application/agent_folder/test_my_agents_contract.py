"""기존 `/agents/my` 응답 모양 고정 — sidebar-agent-folders Plan FR-17, Design §8.2 B19.

사이드바 응답(SidebarAgentSummary)이 MyAgentSummary를 상속하므로, 상속을 이유로 기존 스키마에
필드가 추가되지 않았는지 확인한다. 스토어 탭·게시 모달이 이 응답을 쓴다.
"""

from src.application.agent_builder.schemas import ListMyAgentsResponse, MyAgentSummary
from src.application.agent_folder.schemas import SidebarAgentSummary

MY_AGENT_FIELDS = {
    "agent_id",
    "name",
    "description",
    "source_type",
    "visibility",
    "temperature",
    "owner_user_id",
    "forked_from",
    "is_pinned",
    "openers",
    "llm_model_id",
    "created_at",
}


def test_my_agent_summary_fields_unchanged():
    assert set(MyAgentSummary.model_fields) == MY_AGENT_FIELDS


def test_list_my_agents_response_fields_unchanged():
    assert set(ListMyAgentsResponse.model_fields) == {"agents", "total", "page", "size"}


def test_sidebar_summary_only_adds_two_fields():
    assert set(SidebarAgentSummary.model_fields) - MY_AGENT_FIELDS == {
        "is_favorite",
        "folder_ids",
    }
