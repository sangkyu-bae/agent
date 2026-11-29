"""document-theme DI 배선 테스트 (Design §9·§11, DB-001 단일 세션).

- 테마 팩토리가 실제 저장소를 요청 세션 하나로 묶는지
- 라우터 플레이스홀더가 override 되고 라우트가 openapi 에 등록됐는지
- 에이전트 생성·수정·조회 UseCase 에 ThemeAccessChecker 가 같은 세션으로 주입되는지
  (미주입이면 테마 연결 요청이 '구성 미초기화' 오류로 떨어진다)
"""
from unittest.mock import MagicMock

from src.api.main import app, create_document_theme_factories
from src.api.routes.document_theme_router import (
    get_create_document_theme_use_case,
    get_delete_document_theme_use_case,
    get_get_document_theme_use_case,
    get_list_document_themes_use_case,
    get_preview_document_theme_use_case,
    get_update_document_theme_use_case,
)
from src.application.document_theme.access_checker import ThemeAccessChecker
from src.infrastructure.department.department_repository import DepartmentRepository
from src.infrastructure.document_theme.document_theme_repository import (
    DocumentThemeRepository,
)

_PLACEHOLDERS = (
    get_create_document_theme_use_case,
    get_get_document_theme_use_case,
    get_list_document_themes_use_case,
    get_update_document_theme_use_case,
    get_delete_document_theme_use_case,
    get_preview_document_theme_use_case,
)


def test_factories_build_real_repositories_on_one_session():
    session = MagicMock()
    for factory in create_document_theme_factories()[:5]:
        uc = factory(session=session)
        assert isinstance(uc._repo, DocumentThemeRepository)
        assert uc._repo._session is session
        dept = getattr(uc, "_dept_repo", None)
        if dept is not None:
            assert isinstance(dept, DepartmentRepository)
            assert dept._session is session


def test_mutating_factories_commit_before_response():
    """화면 확인에서 발견: 기본 scope('request')는 응답을 보낸 뒤 커밋 → 프론트가 201 직후
    다른 연결로 목록을 다시 읽으면 새 테마가 빠진다(실측 4/10). 변경 API는 응답 전에 커밋한다."""
    import inspect

    create_f, get_f, list_f, update_f, delete_f, _ = create_document_theme_factories()
    for factory in (create_f, update_f, delete_f):
        dep = inspect.signature(factory).parameters["session"].default
        assert getattr(dep, "scope", None) == "function", factory.__name__


def test_logo_limit_comes_from_settings():
    from src.config import settings

    create_f, _, _, update_f, _, preview_f = create_document_theme_factories()
    assert create_f(session=MagicMock())._logo_max_kb == settings.document_theme_logo_max_kb
    assert update_f(session=MagicMock())._logo_max_kb == settings.document_theme_logo_max_kb
    assert preview_f(session=MagicMock())._logo_max_kb == settings.document_theme_logo_max_kb


def test_preview_factory_wires_applier_and_adapter_on_request_session():
    from src.infrastructure.document_extractor.document_conversion_adapter import (
        DocumentConversionAdapter,
    )
    from src.infrastructure.document_theme.theme_applier import ThemeApplier

    session = MagicMock()
    uc = create_document_theme_factories()[5](session=session)
    assert isinstance(uc._applier, ThemeApplier)
    assert isinstance(uc._adapter, DocumentConversionAdapter)
    assert uc._adapter._repository._session is session
    assert uc._adapter._font_embedder is not None


def test_runtime_generator_and_compiler_get_theme_wiring():
    """생성 노드 경로: DocumentGenerator에 ThemeApplier, 컴파일러에 테마 조회기가 주입된다."""
    from src.api.routes.agent_builder_router import get_run_agent_use_case
    from src.infrastructure.document_theme.document_theme_repository import (
        SessionScopedDocumentThemeReader,
    )
    from src.infrastructure.document_theme.theme_applier import ThemeApplier

    uc = app.dependency_overrides[get_run_agent_use_case](session=MagicMock())
    compiler = uc._compiler
    assert isinstance(compiler._document_theme_reader, SessionScopedDocumentThemeReader)
    assert isinstance(compiler._document_generator._theme_applier, ThemeApplier)


def test_placeholders_are_overridden_in_app():
    for dep in _PLACEHOLDERS:
        assert dep in app.dependency_overrides


def test_routes_are_registered_in_openapi():
    paths = app.openapi()["paths"]
    assert set(paths["/api/v1/document-themes"]) == {"get", "post"}
    assert set(paths["/api/v1/document-themes/{theme_id}"]) == {"get", "put", "delete"}
    assert set(paths["/api/v1/document-themes/preview"]) == {"post"}


def test_agent_use_cases_get_theme_checker_on_request_session():
    from src.api.routes.agent_builder_router import (
        get_create_agent_use_case,
        get_get_agent_use_case,
        get_update_agent_use_case,
    )

    for dep in (get_create_agent_use_case, get_update_agent_use_case, get_get_agent_use_case):
        session = MagicMock()
        uc = app.dependency_overrides[dep](session=session)
        checker = uc._theme_access_checker
        assert isinstance(checker, ThemeAccessChecker), type(uc).__name__
        assert checker._repo._session is session
        assert checker._dept_repo._session is session
