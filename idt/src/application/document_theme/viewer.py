"""열람자 부서 조회 헬퍼.

User 엔티티에는 소속 부서 목록이 없으므로 부서 저장소에서 조회한다
(스킬 목록 조회와 같은 방식). user_id가 정수가 아니면(테스트·외부 호출) 부서 없음으로 본다.
"""
from src.domain.department.interfaces import DepartmentRepositoryInterface


async def resolve_department_ids(
    dept_repo: DepartmentRepositoryInterface | None, user_id: str, request_id: str
) -> list[str]:
    if dept_repo is None:
        return []
    try:
        numeric_id = int(user_id)
    except (TypeError, ValueError):
        return []
    rows = await dept_repo.find_departments_by_user(numeric_id, request_id)
    return [r.department_id for r in rows]


async def ensure_owner_department(
    dept_repo: DepartmentRepositoryInterface | None,
    owner_user_id: str,
    visibility: str,
    department_id: str | None,
    request_id: str,
) -> None:
    """G-4: 부서 공개는 소유자가 속한 부서로만 할 수 있다.

    Raises:
        ValueError: 소속되지 않은 부서 (라우터에서 422)
    """
    if visibility != "department" or not department_id:
        return
    owned = await resolve_department_ids(dept_repo, owner_user_id, request_id)
    if department_id not in owned:
        raise ValueError("department_id: 소속된 부서로만 공개할 수 있습니다")
