"""Optional web-search provider for evidence discovery.

Search *finds candidates*; it never applies evidence by itself. A human
(or the attach-evidence API, after review) decides which sources enter
the asset record, where the existing URL/datasheet ingestion + conflict
resolution pipeline takes over.

Providers are injectable: ``fetcher(url) -> str`` performs the HTTP GET.
The default fetcher uses urllib against DuckDuckGo's HTML endpoint.
When no provider is configured the search entry point raises
:class:`EvidenceSearchUnavailable` with an explicit reason instead of
pretending to search.
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse
import urllib.request
from typing import Any, Callable

from previs.config.settings import settings


class EvidenceSearchUnavailable(RuntimeError):
    pass


def _default_fetcher(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "previs-director-ai/0.3 (evidence search)"})
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 - public search endpoint
        return resp.read(2_000_000).decode("utf-8", "ignore")


_RESULT_RE = re.compile(
    r'<a[^>]+class="result__a"[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>'
    r'(?:(?!</a>).)*?<a[^>]+class="result__snippet"[^>]*>(?P<snippet>.*?)</a>',
    re.DOTALL,
)
_TAG_RE = re.compile(r"<[^>]+>")


def _clean(text: str) -> str:
    return _html.unescape(_TAG_RE.sub("", text or "")).strip()


def parse_duckduckgo_html(page: str, max_results: int = 5) -> list[dict[str, str]]:
    """Parse DuckDuckGo HTML results into {title, url, snippet} dicts."""

    results: list[dict[str, str]] = []
    for match in _RESULT_RE.finditer(page or ""):
        href = _html.unescape(match.group("href"))
        query = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        target = (query.get("uddg") or [href])[0]
        results.append({"title": _clean(match.group("title")), "url": target, "snippet": _clean(match.group("snippet"))})
        if len(results) >= max_results:
            break
    return results


class DuckDuckGoEvidenceSearch:
    """DuckDuckGo HTML search provider (no API key required)."""

    name = "duckduckgo"

    def __init__(self, fetcher: Callable[[str], str] | None = None, endpoint: str = "https://html.duckduckgo.com/html/"):
        self._fetcher = fetcher or _default_fetcher
        self.endpoint = endpoint

    def search(self, query: str, max_results: int = 5) -> list[dict[str, str]]:
        if not (query or "").strip():
            raise EvidenceSearchUnavailable("empty search query")
        url = f"{self.endpoint}?{urllib.parse.urlencode({'q': query})}"
        try:
            page = self._fetcher(url)
        except Exception as exc:
            raise EvidenceSearchUnavailable(f"evidence search request failed: {exc}") from exc
        return parse_duckduckgo_html(page, max_results=max_results)


def get_evidence_search_provider(fetcher: Callable[[str], str] | None = None) -> DuckDuckGoEvidenceSearch:
    provider = (getattr(settings, "evidence_search_provider", "none") or "none").strip().lower()
    if provider in ("", "none"):
        raise EvidenceSearchUnavailable(
            "no evidence search provider configured (set EVIDENCE_SEARCH_PROVIDER=duckduckgo)"
        )
    if provider == "duckduckgo":
        return DuckDuckGoEvidenceSearch(fetcher=fetcher)
    raise EvidenceSearchUnavailable(f"unknown evidence search provider: {provider!r} (supported: duckduckgo, none)")


def search_evidence(query: str, max_results: int = 5, fetcher: Callable[[str], str] | None = None) -> dict[str, Any]:
    provider = get_evidence_search_provider(fetcher=fetcher)
    results = provider.search(query, max_results=max_results)
    return {"provider": provider.name, "query": query, "results": results}
