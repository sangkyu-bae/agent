"""파이프라인용 도구 어댑터 2종 — Design §2.3 / §6.1.

- CatalogCandidateReader: tool_catalog 전체 활성 → ToolCandidate 후보.
- NullToolSelector: 셀렉터(LLM) 미구성 시의 강하 구현 — 파이프라인이
  degraded 로 진행할 수 있게 항상 fallback 을 돌려준다.
"""
from collections.abc import Sequence

from src.domain.agent_create_pipeline.interfaces import ToolCandidateReaderPort
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.mcp_registry.interfaces import MCPServerRegistryRepositoryInterface
from src.domain.tool_catalog.interfaces import ToolCatalogRepositoryInterface
from src.domain.tool_selection.aliasing import group_key
from src.domain.tool_selection.interfaces.tool_selector_port import ToolSelectorPort
from src.domain.tool_selection.schemas import (
    SelectionResult,
    ToolCandidate,
    ToolSource,
)

_REQUEST_ID = "agent-pipeline-candidates"


class CatalogCandidateReader(ToolCandidateReaderPort):
    """tool_catalog 활성 전체를 셀렉터 후보로 투영한다.

    tool_id 는 카탈로그 표기를 그대로 쓴다 — 이중 네임스페이스 변환은
    저장·런타임 경계의 책임이며 여기서 하지 않는다 (도구 규칙).
    """

    def __init__(
        self,
        repository: ToolCatalogRepositoryInterface,
        logger: LoggerInterface,
        server_repository: MCPServerRegistryRepositoryInterface | None = None,
    ) -> None:
        self._repository = repository
        self._logger = logger
        self._server_repository = server_repository

    async def list_active(self) -> tuple[ToolCandidate, ...]:
        """포트 계약: 예외 금지 — 실패는 빈 튜플 + warning (degraded 강하)."""
        try:
            entries = await self._repository.list_active(_REQUEST_ID)
        except Exception as e:
            self._logger.warning(
                "pipeline candidate load failed — empty candidates",
                exception=e,
            )
            return ()
        servers = await self._server_labels()
        candidates = []
        for entry in entries:
            name, description = servers.get(group_key(entry.tool_id), (None, None))
            candidates.append(
                ToolCandidate(
                    tool_id=entry.tool_id,
                    name=entry.name,
                    description=entry.description or "",
                    source=_to_source(entry.source),
                    server_name=name,
                    server_description=description,
                    category=entry.category,
                )
            )
        return tuple(candidates)

    async def _server_labels(self) -> dict[str, tuple[str, str]]:
        """``mcp:{server_id}`` → (서버 이름, 설명). 실패·미주입이면 빈 맵.

        tool-recommendation-coverage §3.5: 셀렉터가 후보를 서버별로 묶고
        사람이 읽는 서버 이름을 머리말에 쓴다. 조회 실패는 선별을 막지 않는다.
        """
        if self._server_repository is None:
            return {}
        try:
            servers = await self._server_repository.find_all_active(_REQUEST_ID)
        except Exception as e:
            self._logger.warning(
                "pipeline server label load failed — unnamed groups",
                exception=e,
            )
            return {}
        return {
            f"mcp:{server.id}": (server.name, server.description or "")
            for server in servers
        }


class NullToolSelector(ToolSelectorPort):
    """셀렉터 미구성 시 강하 구현 — LLM 호출 없이 required 만 통과.

    ToolSelectorPort 계약(예외 금지·required 보존·축소만)을 그대로 지키므로
    파이프라인은 구성 여부를 모른 채 steps.tools=degraded 로 관측한다.
    """

    async def select(
        self,
        query: str,
        candidates: Sequence[ToolCandidate],
        *,
        required_ids: Sequence[str] = (),
        request_id: str = "",
    ) -> SelectionResult:
        deduped = tuple(dict.fromkeys(required_ids))
        return SelectionResult(
            selected_ids=(),
            required_ids=deduped,
            final_ids=deduped,
            candidate_count=len(candidates),
            fallback=True,
            reason="도구 셀렉터 미구성 — 지정 도구만 사용",
        )


def _to_source(raw: str) -> ToolSource:
    try:
        return ToolSource(raw)
    except ValueError:
        return ToolSource.INTERNAL
