"""SQLAlchemy ORM 모델: desktop_procedure, desktop_run (V127). DDL 이 진실이다.

Design Ref: windows-desktop-agent §3.3
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.persistence.models.base import Base


class DesktopProcedureModel(Base):
    __tablename__ = "desktop_procedure"
    __table_args__ = (
        UniqueConstraint(
            "procedure_key", "version", name="uq_desktop_procedure_version"
        ),
        Index("ix_desktop_procedure_active", "is_active"),
        {"comment": "PC 작업 절차 (windows-desktop-agent)"},
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, comment="행 ID (UUID). 버전마다 다르다"
    )
    procedure_key: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="버전이 바뀌어도 같은 절차 식별자"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, comment="1부터 증가")
    name: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="화면 표시 이름"
    )
    description: Mapped[str] = mapped_column(
        String(500), nullable=False, comment="LLM 이 절차를 고를 때 읽는 설명"
    )
    definition: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, comment="대상·입력값·단계 JSON"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, comment="절차마다 최대 1개 버전만 1"
    )
    created_by: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="등록한 관리자 user_id"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="등록 시각 (UTC)"
    )


class DesktopRunModel(Base):
    __tablename__ = "desktop_run"
    __table_args__ = (
        Index("ix_desktop_run_user", "user_id", "created_at"),
        {"comment": "PC 작업 실행 기록. 요청문·입력값·화면 값은 저장하지 않는다"},
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, comment="실행 ID (UUID)"
    )
    user_id: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="실행한 사용자"
    )
    device_id: Mapped[str] = mapped_column(
        String(36), nullable=False, comment="앱이 만든 장치 ID"
    )
    procedure_id: Mapped[str] = mapped_column(
        String(36), nullable=False, comment="실행한 절차 버전 (소프트 참조)"
    )
    source: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="llm | manual"
    )
    llm_model_id: Mapped[str | None] = mapped_column(
        String(36), comment="manual 이면 NULL"
    )
    llm_boundary: Mapped[str | None] = mapped_column(
        String(10), comment="internal | external"
    )
    input_tokens: Mapped[int | None] = mapped_column(
        Integer, comment="LLM 입력 토큰 수"
    )
    output_tokens: Mapped[int | None] = mapped_column(
        Integer, comment="LLM 출력 토큰 수"
    )
    values_edited: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        comment="직원이 LLM 값을 고치거나 채웠는가",
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="실행 상태 (설계서 §3.4)"
    )
    stopped_step: Mapped[int | None] = mapped_column(
        Integer, comment="멈춘 단계 번호 (1부터)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="생성 시각 (UTC)"
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime, comment="실행 시작 시각 (UTC)"
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime, comment="종료 시각 (UTC)"
    )
