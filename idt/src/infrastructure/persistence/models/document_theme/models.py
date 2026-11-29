"""SQLAlchemy ORM 모델: document_theme (document-theme Design §3.3, V103 매핑).

departments FK는 DDL(V103)에만 둔다 — ORM에 두면 departments 테이블이 없는
SQLite create_all 테스트가 깨진다 (skill_definition 선례).
"""
from datetime import datetime

from sqlalchemy import JSON, DateTime, Enum as SAEnum, LargeBinary, String
from sqlalchemy.dialects.mysql import MEDIUMBLOB
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.persistence.models.base import Base


class DocumentThemeModel(Base):
    __tablename__ = "document_theme"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="테마 ID (UUID)")
    user_id: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True, comment="소유자 user_id"
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False, comment="테마 이름")
    description: Mapped[str] = mapped_column(
        String(500), nullable=False, default="", comment="테마 설명"
    )
    spec: Mapped[dict] = mapped_column(
        JSON, nullable=False, comment="ThemeSpec (schema_version 포함)"
    )
    logo: Mapped[bytes | None] = mapped_column(
        LargeBinary().with_variant(MEDIUMBLOB(), "mysql"),
        nullable=True,
        comment="로고 원본 (PNG/JPEG)",
    )
    logo_mime: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="로고 MIME (image/png|image/jpeg)"
    )
    visibility: Mapped[str] = mapped_column(
        SAEnum("private", "department", "public", name="document_theme_visibility"),
        nullable=False,
        default="private",
        index=True,
        comment="공개 범위",
    )
    department_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, comment="부서 공개 시 부서 ID"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", comment="active|deleted"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="생성 시각 (UTC)")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="수정 시각 (UTC)")
