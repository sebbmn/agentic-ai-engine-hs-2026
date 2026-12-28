"""Unit tests for the Open Knowledge Format (OKF) knowledge base and ADK BaseToolset."""

import asyncio
from pathlib import Path

from app.context.okf import DEFAULT_CORPUS_DIR, OkfKnowledgeBase, OkfToolset


def test_okf_corpus_loads_all_nodes():
    kb = OkfKnowledgeBase(DEFAULT_CORPUS_DIR)
    nodes = kb.list_nodes()
    ids = {n["id"] for n in nodes}

    assert len(nodes) >= 6
    assert {
        "valuation-benchmarks",
        "unit-economics",
        "market-sizing",
        "regulatory-eu-risks",
        "moat-and-defensibility",
        "pitch-red-flags",
    }.issubset(ids)

    # Compact index entries must not leak full Markdown bodies (progressive loading).
    for entry in nodes:
        assert "content" not in entry
        assert entry["title"]
        assert entry["summary"]


def test_okf_filter_and_search():
    kb = OkfKnowledgeBase(DEFAULT_CORPUS_DIR)

    reg_nodes = kb.list_nodes(tag="regulation")
    assert [n["id"] for n in reg_nodes] == ["regulatory-eu-risks"]

    matches = kb.search("EU AI Act GDPR compliance")
    assert matches
    assert matches[0]["id"] == "regulatory-eu-risks"

    val_matches = kb.search("seed pre-money valuation equity")
    assert val_matches
    assert val_matches[0]["id"] == "valuation-benchmarks"


def test_okf_read_node_and_semantic_links():
    kb = OkfKnowledgeBase(DEFAULT_CORPUS_DIR)

    node = kb.read_node("valuation-benchmarks")
    assert node is not None
    assert node["provenance"]
    assert "Seed" in node["content"]
    assert any(link["target"] == "unit-economics" for link in node["outgoing_links"])
    assert any(link["source"] == "unit-economics" for link in node["incoming_links"])

    graph = kb.get_linked_nodes("valuation-benchmarks")
    assert graph is not None
    assert graph["outgoing"]
    assert graph["incoming"]

    assert kb.read_node("does-not-exist") is None
    assert kb.get_linked_nodes("does-not-exist") is None


def test_okf_toolset_exposes_adk_tools(tmp_path: Path):
    sample = tmp_path / "alpha.md"
    sample.write_text(
        "---\n"
        "id: alpha\n"
        "title: Alpha Note\n"
        "type: concept\n"
        "tags: [demo]\n"
        "summary: Short alpha summary.\n"
        "links:\n"
        "  - target: beta\n"
        "    relation: related_to\n"
        "---\n"
        "# Alpha\nBody content here.\n",
        encoding="utf-8",
    )

    toolset = OkfToolset(tmp_path)
    tools = asyncio.run(toolset.get_tools())
    tool_map = {t.name: t for t in tools}

    assert set(tool_map.keys()) == {
        "list_okf_nodes",
        "search_okf_nodes",
        "read_okf_node",
        "get_linked_okf_nodes",
    }

    listed = tool_map["list_okf_nodes"].func()
    assert listed["status"] == "ok"
    assert listed["count"] == 1

    found = tool_map["search_okf_nodes"].func(query="alpha")
    assert found["matches"][0]["id"] == "alpha"

    loaded = tool_map["read_okf_node"].func(node_id="alpha")
    assert loaded["status"] == "ok"
    assert "Body content here." in loaded["node"]["content"]

    missing = tool_map["read_okf_node"].func(node_id="nope")
    assert missing["status"] == "not_found"
    assert "alpha" in missing["available_ids"]
