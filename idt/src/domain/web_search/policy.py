"""Domain policy for web search operations."""

from html import unescape
from urllib.parse import unquote, urlsplit


class WebSearchPolicy:
    """Policy rules for web search validation.

    Defines constants and validation rules for web search queries.
    """

    MIN_QUERY_LENGTH = 5
    MAX_QUERY_LENGTH = 500
    DEFAULT_MAX_RESULTS = 3
    MAX_RESULTS_LIMIT = 10

    @staticmethod
    def validate_query(query: str | None) -> bool:
        """Validate a search query.

        Args:
            query: The search query to validate.

        Returns:
            True if the query is valid, False otherwise.
        """
        if query is None:
            return False

        stripped_query = query.strip()

        if not stripped_query:
            return False

        if len(stripped_query) < WebSearchPolicy.MIN_QUERY_LENGTH:
            return False

        if len(stripped_query) > WebSearchPolicy.MAX_QUERY_LENGTH:
            return False

        return True

    @staticmethod
    def validate_max_results(max_results: int | None) -> int:
        """Validate and normalize max_results value.

        Args:
            max_results: The requested maximum number of results.

        Returns:
            Validated max_results value within acceptable bounds.
        """
        if max_results is None or max_results < 1:
            return WebSearchPolicy.DEFAULT_MAX_RESULTS

        if max_results > WebSearchPolicy.MAX_RESULTS_LIMIT:
            return WebSearchPolicy.MAX_RESULTS_LIMIT

        return max_results


class SourceAdoptionPolicy:
    """답변 재료로 채택한 출처를 검색 기록과 대조한다 (web-search-freshness §4.2)."""

    @staticmethod
    def within(rows: dict[str, str], seen: list[str]) -> dict[str, str]:
        """이번 검색에서 나온 주소의 행만 남긴다. 다른 검색의 행은 판단하지 않는다."""
        keys = {key for url in seen if (key := _url_key(url))}
        return {row_id: url for row_id, url in rows.items() if _url_key(url) in keys}

    @staticmethod
    def decide(
        rows: dict[str, str], sources: list[str] | None,
    ) -> dict[str, bool | None]:
        """{행 id: URL} → {행 id: 채택 여부}. 판단할 수 없으면 None이다.

        `sources`가 None이면 원문을 그대로 넘겨 무엇을 썼는지 모르는 경우이고,
        빈 목록이면 하나도 채택하지 않은 경우다. 기록과 맞지 않는 출처(기관명 등)가
        있으면 어느 행인지 알 수 없으므로 나머지 행을 미사용으로 단정하지 않는다.
        """
        if sources is None:
            return dict.fromkeys(rows)
        adopted = {_url_key(s) for s in sources}
        keys = {row_id: _url_key(url) for row_id, url in rows.items()}
        rest = None if adopted - (set(keys.values()) - {""}) else False
        return {
            row_id: True if key and key in adopted else rest
            for row_id, key in keys.items()
        }


def _url_key(url: str) -> str:
    """표기만 다른 같은 주소를 맞춘다. 쿼리 문자열은 문서를 구분하므로 유지한다."""
    text = unquote(unescape(url or "")).strip()
    try:
        parts = urlsplit(text)
        host = parts.netloc.lower().removeprefix("www.")
    except ValueError:
        return text
    if not host:
        return text
    query = f"?{parts.query}" if parts.query else ""
    return f"{host}{parts.path.rstrip('/')}{query}"
