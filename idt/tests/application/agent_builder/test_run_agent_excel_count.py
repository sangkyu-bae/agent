"""엑셀 첨부 개수 사전 검사 (excel-multi-source-join Design §3.1, module-4).

- 엑셀이 상한을 넘으면 에이전트 로드 전에 TooManyExcelsError
- 상한 이내 엑셀만 있으면 이미지 검사(에이전트·모델 로드) 없이 통과
"""
import pytest
from src.domain.agent_attachment.exceptions import TooManyExcelsError

from tests.application.agent_builder.test_run_agent_image_attachment import (
    _builder,
    _image,
    _use_case,
)


def _excel(n: int) -> dict:
    return {"type": "excel", "file_path": f"/x/{n}.xlsx", "user_id": "user-1",
            "file_name": f"{n}.xlsx"}


def _uc(excel_max_count: int):
    uc, deps = _use_case(builder=_builder())
    uc._excel_max_count = excel_max_count
    return uc, deps


async def _precheck(uc, attachments):
    await uc.precheck_attachments(
        agent_id="a", attachments=attachments, request_id="r",
        viewer_user_id="user-1", viewer_department_ids=[],
    )


class TestExcelCountPrecheck:
    @pytest.mark.asyncio
    async def test_too_many_excels_raises_before_agent_load(self):
        uc, deps = _uc(excel_max_count=2)
        with pytest.raises(TooManyExcelsError, match="최대 2개"):
            await _precheck(uc, [_excel(1), _excel(2), _excel(3)])
        deps["repo"].find_by_id.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_excels_within_limit_skip_image_checks(self):
        uc, deps = _uc(excel_max_count=5)
        await _precheck(uc, [_excel(i) for i in range(5)])
        deps["repo"].find_by_id.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_images_still_checked_with_excels(self):
        uc, deps = _uc(excel_max_count=5)
        await _precheck(uc, [_excel(1), _image()])
        deps["repo"].find_by_id.assert_awaited()

    def test_constructor_param(self):
        import inspect

        from src.application.agent_builder.run_agent_use_case import RunAgentUseCase
        params = inspect.signature(RunAgentUseCase.__init__).parameters
        assert params["excel_max_count"].default == 5
