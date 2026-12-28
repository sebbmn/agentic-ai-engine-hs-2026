"""Wikipedia MCP server – exposes Wikipedia search & article summary tools via MCP.

Meaningfully extends the summarizer agent with encyclopedic background context
and direct article retrieval using Wikipedia's free, keyless REST & Action APIs.

Runs as a standalone HTTP service (streamable HTTP transport), endpoint: /mcp

Run locally:
    python mcp_servers/wikipedia/server.py        # → http://127.0.0.1:8003/mcp

Run in Docker:
    docker build -t wikipedia-mcp mcp_servers/wikipedia
    docker run -p 8003:8080 wikipedia-mcp         # → http://localhost:8003/mcp
"""

from __future__ import annotations

import os
import re
from urllib.parse import quote

import httpx

HTTP_TIMEOUT = 10.0
USER_AGENT = "AgenticAIEngineeringCourse/1.0 (https://github.com/Sciform/agentic-ai-engine-hs-2026)"
_ALLOWED_LANG = re.compile(r"^[a-z]{2,3}(-[a-z]{2,4})?$")
_HOST = os.getenv("HOST", "127.0.0.1")
_PORT = int(os.getenv("PORT", "8003"))

# Support both mcp 2.x (MCPServer, installed in local .venv) and mcp 1.x (FastMCP).
try:
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("wikipedia")
    _RUN_KWARGS: dict = {"host": _HOST, "port": _PORT, "stateless_http": True}
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("wikipedia", host=_HOST, port=_PORT, stateless_http=True)
    _RUN_KWARGS = {}


def _normalize_lang(language: str) -> str:
    lang = (language or "en").strip().lower()
    return lang if _ALLOWED_LANG.match(lang) else "en"


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


@server.tool()
def search_wikipedia(query: str, language: str = "en", limit: int = 5) -> dict:
    """Search Wikipedia articles matching a query.

    Args:
        query: Search term or topic, e.g. "Model Context Protocol" or "Basel".
        language: Wikipedia language edition code (e.g. "en", "de", "fr"). Defaults to "en".
        limit: Maximum number of search hits (1..10, default 5).

    Returns:
        List of matching Wikipedia articles with title, snippet, and URL.
    """
    query = query.strip()
    if not query:
        return {"status": "error", "message": "Search query must not be empty."}
    lang = _normalize_lang(language)
    srlimit = max(1, min(int(limit), 10))

    try:
        with httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(
                f"https://{lang}.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": srlimit,
                    "format": "json",
                    "utf8": 1,
                },
            )
            resp.raise_for_status()
            hits = resp.json().get("query", {}).get("search", [])
    except httpx.HTTPError as exc:
        return {"status": "error", "message": f"Wikipedia search failed: {exc}"}

    results = [
        {
            "title": item.get("title", ""),
            "snippet": _strip_html(item.get("snippet", "")),
            "url": f"https://{lang}.wikipedia.org/wiki/{quote(item.get('title', '').replace(' ', '_'))}",
        }
        for item in hits
    ]
    return {
        "status": "ok",
        "language": lang,
        "query": query,
        "results": results,
    }


@server.tool()
def get_wikipedia_summary(title: str, language: str = "en") -> dict:
    """Fetch the structured summary and key facts of a Wikipedia article.

    Args:
        title: Exact or approximate Wikipedia article title, e.g. "FastAPI".
        language: Wikipedia language edition code (e.g. "en", "de", "fr"). Defaults to "en".

    Returns:
        Article title, short description, plain-text extract, and canonical URL.
    """
    title = title.strip()
    if not title:
        return {"status": "error", "message": "Article title must not be empty."}
    lang = _normalize_lang(language)
    slug = quote(title.replace(" ", "_"), safe="")

    try:
        with httpx.Client(
            timeout=HTTP_TIMEOUT,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ) as client:
            resp = client.get(f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{slug}")
            if resp.status_code == 404:
                return {
                    "status": "not_found",
                    "message": f"No Wikipedia article titled '{title}' on {lang}.wikipedia.org.",
                }
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPError as exc:
        return {"status": "error", "message": f"Wikipedia summary request failed: {exc}"}

    return {
        "status": "ok",
        "language": lang,
        "title": data.get("title", title),
        "description": data.get("description", ""),
        "extract": data.get("extract", ""),
        "url": data.get("content_urls", {}).get("desktop", {}).get("page", ""),
    }


if __name__ == "__main__":
    server.run(transport="streamable-http", **_RUN_KWARGS)
