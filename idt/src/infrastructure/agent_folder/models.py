"""SQLAlchemy ORM 모델: user_agent_favorite, agent_folder, agent_folder_item (V107).

Design Ref: sidebar-agent-folders §3.3. DDL이 진실이다 — ORM에는 FK를 선언하지 않는다.
agent_folder_item → agent_folder 의 ON DELETE CASCADE 는 SQL에만 있고, 저장소는
폴더 삭제 시 소속 행을 직접 지워 SQLite 테스트와 MySQL 양쪽에서 같은 결과를 낸다.
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.persistence.models.base import Base


class UserAgentFavoriteModel(Base):
    __tablename__ = "user_agent_favorite"
    __table_args__ = (
        UniqueConstraint("user_id", "agent_id", name="uq_user_agent_favorite"),
        {"comment": "사이드바 즐겨찾기 (sidebar-agent-folders)"},
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="행 ID (UUID)")
    user_id: Mapped[str] = mapped_column(String(100), nullable=False, comment="사용자 ID")
    agent_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True, comment="에이전트 ID (소프트 참조)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="즐겨찾기 시각 (UTC)"
    )


class AgentFolderModel(Base):
    __tablename__ = "agent_folder"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_agent_folder_user_name"),
        {"comment": "사이드바 사용자 폴더 (sidebar-agent-folders)"},
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="폴더 ID (UUID)")
    user_id: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True, comment="소유자 user_id"
    )
    name: Mapped[str] = mapped_column(
        String(30), nullable=False, comment="폴더 이름 (앞뒤 공백 제거)"
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="수동 정렬 예약 (미사용)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="생성 시각 (UTC)"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="수정 시각 (UTC)"
    )


class AgentFolderItemModel(Base):
    __tablename__ = "agent_folder_item"
    __table_args__ = {"comment": "폴더-에이전트 소속 (다중 소속 허용)"}

    folder_id: Mapped[str] = mapped_column(
        String(36), primary_key=True, comment="폴더 ID"
    )
    agent_id: Mapped[str] = mapped_column(
        String(36), primary_key=True, index=True, comment="에이전트 ID (소프트 참조)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="추가 시각 (UTC)"
    )
