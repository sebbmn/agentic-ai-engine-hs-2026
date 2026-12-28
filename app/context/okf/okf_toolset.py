"""Open Knowledge Format (OKF) – structured knowledge base and custom ADK BaseToolset.

OKF represents domain knowledge as human-readable Markdown files enriched with
YAML frontmatter metadata and explicit semantic links between nodes:

    ---
    id: unit-economics
    title: Startup Unit Economics Benchmarks
    type: rubric
    tags: [saas, metrics, ltv, cac]
    summary: Key margin, LTV/CAC, and payback thresholds for early-stage startups.
    provenance: Internal VC Investment Committee Handbook (2026)
    links:
      - target: valuation-benchmarks
        relation: informs
        note: Strong unit economics justify higher revenue multiples.
    ---
    # Startup Unit Economics Benchmarks
    ...

Progressive context loading (avoiding context rot):
  1. `list_okf_nodes`       – lightweight catalog (id, title, tags, summary only)
  2. `search_okf_nodes`     – filter/rank nodes by query or tag
  3. `read_okf_node`        – load full Markdown content + provenance + links for one node
  4. `get_linked_okf_nodes` – traverse outgoing and incoming semantic links from a node
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re

import structlog
import yaml
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.base_toolset import BaseToolset
from google.adk.tools.function_tool import FunctionTool

logger = structlog.get_logger(__name__)

DEFAULT_CORPUS_DIR = Path(__file__).resolve().parent / "corpus"

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)


@dataclass(frozen=True)
class OkfLink:
    """Directed semantic link from one OKF node to another."""

    target: str
    relation: str = "related_to"
    note: str = ""

    def to_dict(self) -> dict:
        data = {"target": self.target, "relation": self.relation}
        if self.note:
            data["note"] = self.note
        return data


@dataclass(frozen=True)
class OkfNode:
    """A single OKF knowledge document parsed from Markdown + YAML frontmatter."""

    id: str
    title: str
    node_type: str
    summary: str
    tags: tuple[str, ...]
    provenance: str
    updated: str
    links: tuple[OkfLink, ...]
    body: str
    source_file: str
    extra_metadata: dict = field(default_factory=dict)

    def to_index_entry(self) -> dict:
        """Compact metadata for progressive discovery without loading full text."""
        return {
            "id": self.id,
            "title": self.title,
            "type": self.node_type,
            "tags": list(self.tags),
            "summary": self.summary,
            "link_count": len(self.links),
        }

    def to_full_dict(self, incoming_links: list[dict] | None = None) -> dict:
        """Full node representation including Markdown body, provenance, and links."""
        return {
            "id": self.id,
            "title": self.title,
            "type": self.node_type,
            "tags": list(self.tags),
            "summary": self.summary,
            "provenance": self.provenance,
            "updated": self.updated,
            "source_file": self.source_file,
            "outgoing_links": [link.to_dict() for link in self.links],
            "incoming_links": incoming_links or [],
            "content": self.body,
        }


def parse_okf_file(path: Path) -> OkfNode:
    """Parse one OKF Markdown file with YAML frontmatter into an ``OkfNode``."""
    raw = path.read_text(encoding="utf-8")
    match = _FRONTMATTER_RE.match(raw)
    if not match:
        raise ValueError(f"OKF file {path.name} is missing YAML frontmatter (--- ... ---).")

    frontmatter_text, body = match.group(1), match.group(2).strip()
    meta = yaml.safe_load(frontmatter_text) or {}
    if not isinstance(meta, dict):
        raise ValueError(f"OKF frontmatter in {path.name} must be a YAML mapping.")

    node_id = str(meta.get("id") or path.stem).strip()
    title = str(meta.get("title") or node_id).strip()
    node_type = str(meta.get("type") or "concept").strip()
    summary = str(meta.get("summary") or "").strip()
    tags = tuple(str(t).strip().lower() for t in (meta.get("tags") or []) if str(t).strip())
    provenance = str(meta.get("provenance") or "").strip()
    updated = str(meta.get("updated") or "").strip()

    links: list[OkfLink] = []
    for item in meta.get("links") or []:
        if isinstance(item, str):
            links.append(OkfLink(target=item.strip()))
        elif isinstance(item, dict) and item.get("target"):
            links.append(
                OkfLink(
                    target=str(item["target"]).strip(),
                    relation=str(item.get("relation") or "related_to").strip(),
                    note=str(item.get("note") or "").strip(),
                )
            )

    known = {"id", "title", "type", "summary", "tags", "provenance", "updated", "links"}
    extra = {k: v for k, v in meta.items() if k not in known}

    return OkfNode(
        id=node_id,
        title=title,
        node_type=node_type,
        summary=summary,
        tags=tags,
        provenance=provenance,
        updated=updated,
        links=tuple(links),
        body=body,
        source_file=path.name,
        extra_metadata=extra,
    )


class OkfKnowledgeBase:
    """In-memory index over a directory of OKF Markdown + YAML files."""

    def __init__(self, corpus_dir: Path | str = DEFAULT_CORPUS_DIR) -> None:
        self.corpus_dir = Path(corpus_dir)
        self._nodes: dict[str, OkfNode] = {}
        self._incoming: dict[str, list[dict]] = {}
        self.reload()

    def reload(self) -> None:
        """Load and index all ``*.md`` OKF files from ``corpus_dir``."""
        nodes: dict[str, OkfNode] = {}
        if self.corpus_dir.is_dir():
            for path in sorted(self.corpus_dir.glob("*.md")):
                if path.name.lower() == "readme.md":
                    continue
                try:
                    node = parse_okf_file(path)
                    nodes[node.id] = node
                except Exception as exc:
                    logger.warning("Skipping invalid OKF file", file=str(path), error=str(exc))

        incoming: dict[str, list[dict]] = {nid: [] for nid in nodes}
        for node in nodes.values():
            for link in node.links:
                if link.target in incoming:
                    incoming[link.target].append(
                        {
                            "source": node.id,
                            "source_title": node.title,
                            "relation": link.relation,
                            "note": link.note,
                        }
                    )

        self._nodes = nodes
        self._incoming = incoming
        logger.info("Loaded OKF corpus", corpus_dir=str(self.corpus_dir), node_count=len(nodes))

    def list_nodes(self, tag: str | None = None, node_type: str | None = None) -> list[dict]:
        """Return compact catalog entries, optionally filtered by tag or type."""
        tag_norm = tag.strip().lower() if tag else None
        type_norm = node_type.strip().lower() if node_type else None
        entries = []
        for node in self._nodes.values():
            if tag_norm and tag_norm not in node.tags:
                continue
            if type_norm and node.node_type.lower() != type_norm:
                continue
            entries.append(node.to_index_entry())
        return entries

    def search(self, query: str, limit: int = 5) -> list[dict]:
        """Rank OKF nodes by keyword matches across title, tags, summary, and body."""
        tokens = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) >= 2]
        if not tokens:
            return self.list_nodes()[:limit]

        scored: list[tuple[int, OkfNode]] = []
        for node in self._nodes.values():
            title_l = node.title.lower()
            tags_l = " ".join(node.tags)
            summary_l = node.summary.lower()
            body_l = node.body.lower()
            score = 0
            for tok in tokens:
                if tok in title_l:
                    score += 5
                if tok in tags_l:
                    score += 4
                if tok in summary_l:
                    score += 3
                if tok in body_l:
                    score += 1
            if score > 0:
                scored.append((score, node))

        scored.sort(key=lambda item: (-item[0], item[1].id))
        return [
            {**node.to_index_entry(), "relevance_score": score}
            for score, node in scored[: max(1, min(limit, 20))]
        ]

    def read_node(self, node_id: str) -> dict | None:
        """Return full content, metadata, provenance, and links for one node."""
        node = self._nodes.get(node_id.strip())
        if node is None:
            return None
        return node.to_full_dict(incoming_links=self._incoming.get(node.id, []))

    def get_linked_nodes(self, node_id: str) -> dict | None:
        """Return compact previews of all outgoing and incoming semantically linked nodes."""
        key = node_id.strip()
        node = self._nodes.get(key)
        if node is None:
            return None

        outgoing = []
        for link in node.links:
            target = self._nodes.get(link.target)
            outgoing.append(
                {
                    "relation": link.relation,
                    "note": link.note,
                    "target": target.to_index_entry() if target else {"id": link.target, "missing": True},
                }
            )

        incoming = []
        for inc in self._incoming.get(key, []):
            src = self._nodes.get(inc["source"])
            incoming.append(
                {
                    "relation": inc["relation"],
                    "note": inc["note"],
                    "source": src.to_index_entry() if src else {"id": inc["source"]},
                }
            )

        return {
            "node_id": node.id,
            "title": node.title,
            "outgoing": outgoing,
            "incoming": incoming,
        }


class OkfToolset(BaseToolset):
    """Custom ADK BaseToolset exposing an Open Knowledge Format (OKF) corpus.

    Supports progressive context loading: agents first inspect lightweight
    metadata (``list_okf_nodes`` / ``search_okf_nodes``), then load only the
    relevant full Markdown nodes (``read_okf_node``) and follow semantic links
    (``get_linked_okf_nodes``).
    """

    def __init__(
        self,
        corpus_dir: Path | str = DEFAULT_CORPUS_DIR,
        *,
        tool_name_prefix: str | None = None,
    ) -> None:
        super().__init__(tool_name_prefix=tool_name_prefix)
        self._kb = OkfKnowledgeBase(corpus_dir)
        self._tools = self._build_tools()

    @property
    def knowledge_base(self) -> OkfKnowledgeBase:
        return self._kb

    def _build_tools(self) -> list[BaseTool]:
        kb = self._kb

        def list_okf_nodes(tag: str = "", node_type: str = "") -> dict:
            """List available OKF knowledge nodes (metadata only, for progressive discovery).

            Args:
                tag: Optional tag filter, e.g. "valuation", "saas", "regulation".
                node_type: Optional type filter, e.g. "benchmark", "rubric", "checklist".
            """
            nodes = kb.list_nodes(tag=tag or None, node_type=node_type or None)
            return {"status": "ok", "count": len(nodes), "nodes": nodes}

        def search_okf_nodes(query: str, limit: int = 4) -> dict:
            """Search the OKF knowledge base by keywords and return matching node summaries.

            Call this first to find relevant knowledge nodes before loading full documents
            with ``read_okf_node``.

            Args:
                query: Keywords describing the topic, e.g. "seed valuation SaaS churn"
                    or "EU AI Act compliance".
                limit: Maximum number of matching nodes to return (default 4).
            """
            matches = kb.search(query=query, limit=limit)
            return {"status": "ok", "query": query, "matches": matches}

        def read_okf_node(node_id: str) -> dict:
            """Load the full Markdown content, provenance, and semantic links of one OKF node.

            Args:
                node_id: Identifier of the node (from ``list_okf_nodes`` or ``search_okf_nodes``),
                    e.g. "valuation-benchmarks" or "regulatory-eu-risks".
            """
            node = kb.read_node(node_id)
            if node is None:
                return {
                    "status": "not_found",
                    "message": f"Unknown OKF node '{node_id}'.",
                    "available_ids": [n["id"] for n in kb.list_nodes()],
                }
            return {"status": "ok", "node": node}

        def get_linked_okf_nodes(node_id: str) -> dict:
            """Follow outgoing and incoming semantic links from an OKF node to discover related knowledge.

            Args:
                node_id: Identifier of the starting OKF node.
            """
            graph = kb.get_linked_nodes(node_id)
            if graph is None:
                return {"status": "not_found", "message": f"Unknown OKF node '{node_id}'."}
            return {"status": "ok", **graph}

        return [
            FunctionTool(list_okf_nodes),
            FunctionTool(search_okf_nodes),
            FunctionTool(read_okf_node),
            FunctionTool(get_linked_okf_nodes),
        ]

    async def get_tools(
        self,
        readonly_context: ReadonlyContext | None = None,
    ) -> list[BaseTool]:
        return list(self._tools)
