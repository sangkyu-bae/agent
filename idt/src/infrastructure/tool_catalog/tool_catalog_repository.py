"""ToolCatalogRepository: tool_catalog MySQL CRUD."""
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.tool_catalog.entity import ToolCatalogEntry
from src.domain.tool_catalog.interfaces import (
    UNSET,
    ToolCatalogRepositoryInterface,
)
from src.infrastructure.tool_catalog.models import ToolCatalogModel


class ToolCatalogRepository(ToolCatalogRepositoryInterface):
    def __init__(self, session: AsyncSession, logger: LoggerInterface) -> None:
        self._session = session
        self._logger = logger

    async def save(self, entry: ToolCatalogEntry, request_id: str) -> ToolCatalogEntry:
        self._logger.info("ToolCatalog save", request_id=request_id, tool_id=entry.tool_id)
        try:
            now = datetime.now(timezone.utc)
            model = ToolCatalogModel(
                id=entry.id,
                tool_id=entry.tool_id,
                source=entry.source,
                mcp_server_id=entry.mcp_server_id,
                name=entry.name,
                description=entry.description,
                requires_env=entry.requires_env or None,
                is_active=entry.is_active,
                is_builtin=entry.is_builtin,
                # mcp-tool-category-routing §3.1: INSERT 분기만 관리자 지정값을
                # 영속한다 (is_builtin D1과 동형). 기본은 NULL = 미분류.
                category=entry.category,
                max_tool_calls=entry.max_tool_calls,
                # approval-gate D§3.3: INSERT 분기만 시드를 영속한다
                # (is_builtin D1 동형). UPDATE 분기는 보존 계약상 제외.
                requires_approval=entry.requires_approval,
                args_summary=entry.args_summary,
                created_at=entry.created_at or now,
                updated_at=entry.updated_at or now,
            )
            self._session.add(model)
            await self._session.flush()
            return entry
        except Exception as e:
            self._logger.error("ToolCatalog save failed", exception=e, request_id=request_id)
            raise

    async def upsert_by_tool_id(
        self, entry: ToolCatalogEntry, request_id: str
    ) -> ToolCatalogEntry:
        self._logger.info("ToolCatalog upsert", request_id=request_id, tool_id=entry.tool_id)
        try:
            existing = await self.find_by_tool_id(entry.tool_id, request_id)
            if existing is not None:
                now = datetime.now(timezone.utc)
                # builtin-tools D2: is_builtin은 SET 절에 절대 포함하지 않는다 —
                # 관리자 토글값이 부팅 sync에 덮어써지지 않는 보존 계약.
                # mcp-tool-category-routing §5 D-02 (FR-03): category /
                # max_tool_calls도 같은 이유로 SET 절에 넣지 않는다. 보존은
                # 코드를 '추가하지 않음'으로 성립하므로 테스트가 계약을 고정한다.
                stmt = (
                    update(ToolCatalogModel)
                    .where(ToolCatalogModel.tool_id == entry.tool_id)
                    .values(
                        name=entry.name,
                        description=entry.description,
                        is_active=entry.is_active,
                        # wizard-tool-dependencies §3.3: sync 소유값이라 SET 한다.
                        args_summary=entry.args_summary,
                        updated_at=now,
                    )
                )
                await self._session.execute(stmt)
                await self._session.flush()
                return entry
            return await self.save(entry, request_id)
        except Exception as e:
            self._logger.error("ToolCatalog upsert failed", exception=e, request_id=request_id)
            raise

    async def find_by_tool_id(
        self, tool_id: str, request_id: str
    ) -> ToolCatalogEntry | None:
        self._logger.info("ToolCatalog find_by_tool_id", request_id=request_id, tool_id=tool_id)
        try:
            stmt = select(ToolCatalogModel).where(ToolCatalogModel.tool_id == tool_id)
            result = await self._session.execute(stmt)
            model = result.scalar_one_or_none()
            if model is None:
                return None
            return self._to_domain(model)
        except Exception as e:
            self._logger.error(
                "ToolCatalog find_by_tool_id failed", exception=e, request_id=request_id
            )
            raise

    async def list_active(self, request_id: str) -> list[ToolCatalogEntry]:
        self._logger.info("ToolCatalog list_active", request_id=request_id)
        try:
            stmt = (
                select(ToolCatalogModel)
                .where(ToolCatalogModel.is_active == True)  # noqa: E712
                .order_by(ToolCatalogModel.source, ToolCatalogModel.name)
            )
            result = await self._session.execute(stmt)
            return [self._to_domain(m) for m in result.scalars().all()]
        except Exception as e:
            self._logger.error("ToolCatalog list_active failed", exception=e, request_id=request_id)
            raise

    async def set_builtin(
        self, tool_id: str, is_builtin: bool, request_id: str
    ) -> ToolCatalogEntry | None:
        """builtin-tools D3: 빌트인 플래그 토글. 대상 미존재 시 None."""
        self._logger.info(
            "ToolCatalog set_builtin",
            request_id=request_id, tool_id=tool_id, is_builtin=is_builtin,
        )
        try:
            stmt = (
                update(ToolCatalogModel)
                .where(ToolCatalogModel.tool_id == tool_id)
                .values(is_builtin=is_builtin, updated_at=datetime.now(timezone.utc))
            )
            result = await self._session.execute(stmt)
            if result.rowcount == 0:
                return None
            await self._session.flush()
            return await self.find_by_tool_id(tool_id, request_id)
        except Exception as e:
            self._logger.error(
                "ToolCatalog set_builtin failed", exception=e, request_id=request_id
            )
            raise

    async def list_builtin(self, request_id: str) -> list[ToolCatalogEntry]:
        """builtin-tools D5: 주입 대상 = is_builtin AND is_active."""
        self._logger.info("ToolCatalog list_builtin", request_id=request_id)
        try:
            stmt = (
                select(ToolCatalogModel)
                .where(
                    ToolCatalogModel.is_builtin == True,  # noqa: E712
                    ToolCatalogModel.is_active == True,  # noqa: E712
                )
                .order_by(ToolCatalogModel.source, ToolCatalogModel.name)
            )
            result = await self._session.execute(stmt)
            return [self._to_domain(m) for m in result.scalars().all()]
        except Exception as e:
            self._logger.error(
                "ToolCatalog list_builtin failed", exception=e, request_id=request_id
            )
            raise

    async def update_metadata(
        self,
        tool_id: str,
        request_id: str,
        *,
        category: str | None = UNSET,
        max_tool_calls: int | None = UNSET,
        requires_approval: bool = UNSET,
    ) -> ToolCatalogEntry | None:
        """mcp-tool-category-routing §4.2: 분류·호출 상한 부분 갱신.

        생략한 인자는 SET 절에 넣지 않는다(부분 갱신). 명시적 None은
        '미분류로 되돌리기'이므로 SET 절에 포함한다 — UNSET 센티널이 둘을
        가른다. 값 검증은 도메인 정책이 상위(UseCase)에서 수행한다.
        """
        self._logger.info(
            "ToolCatalog update_metadata", request_id=request_id, tool_id=tool_id,
        )
        try:
            values: dict = {}
            if category is not UNSET:
                values["category"] = category
            if max_tool_calls is not UNSET:
                values["max_tool_calls"] = max_tool_calls
            # approval-gate D§3.3: 관리자 토글의 유일한 쓰기 경로.
            # sync(upsert)는 이 컬럼을 건드리지 않는다 (보존 계약).
            if requires_approval is not UNSET:
                values["requires_approval"] = requires_approval
            if not values:
                # 변경 요청이 없으면 UPDATE를 실행하지 않는다(불필요한 쓰기 방지).
                return await self.find_by_tool_id(tool_id, request_id)

            values["updated_at"] = datetime.now(timezone.utc)
            stmt = (
                update(ToolCatalogModel)
                .where(ToolCatalogModel.tool_id == tool_id)
                .values(**values)
            )
            result = await self._session.execute(stmt)
            if result.rowcount == 0:
                return None
            await self._session.flush()
            return await self.find_by_tool_id(tool_id, request_id)
        except Exception as e:
            self._logger.error(
                "ToolCatalog update_metadata failed",
                exception=e, request_id=request_id, tool_id=tool_id,
            )
            raise

    async def deactivate_by_mcp_server(
        self, mcp_server_id: str, request_id: str
    ) -> int:
        self._logger.info(
            "ToolCatalog deactivate_by_mcp_server",
            request_id=request_id,
            mcp_server_id=mcp_server_id,
        )
        try:
            stmt = (
                update(ToolCatalogModel)
                .where(
                    ToolCatalogModel.mcp_server_id == mcp_server_id,
                    ToolCatalogModel.is_active == True,  # noqa: E712
                )
                .values(is_active=False, updated_at=datetime.now(timezone.utc))
            )
            result = await self._session.execute(stmt)
            await self._session.flush()
            return result.rowcount
        except Exception as e:
            self._logger.error(
                "ToolCatalog deactivate_by_mcp_server failed",
                exception=e, request_id=request_id,
            )
            raise

    def _to_domain(self, model: ToolCatalogModel) -> ToolCatalogEntry:
        return ToolCatalogEntry(
            id=model.id,
            tool_id=model.tool_id,
            source=model.source,
            name=model.name,
            description=model.description,
            mcp_server_id=model.mcp_server_id,
            requires_env=model.requires_env or [],
            is_active=model.is_active,
            is_builtin=model.is_builtin,
            category=model.category,
            max_tool_calls=model.max_tool_calls,
            requires_approval=model.requires_approval,
            args_summary=model.args_summary,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
